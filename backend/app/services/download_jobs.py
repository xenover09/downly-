"""Background download job manager for the DOWNLY extraction engine.

Jobs run in a small bounded thread pool, report live progress, support
cancellation, pause/resume and retry, and clean up their temporary files when
delivered, cancelled or expired.
"""
from __future__ import annotations

import logging
import os
import secrets
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Optional

from app.core.config import Settings
from app.core.exceptions import DownlyError
from app.services import ytdlp_engine
from app.services.ytdlp_engine import DownloadCancelledError, DownloadPausedError

logger = logging.getLogger("downly.jobs")

ACTIVE_STATUSES = ("queued", "running")
TERMINAL_STATUSES = ("completed", "failed", "cancelled")


@dataclass
class DownloadJob:
    id: str
    status: str
    stage: str
    progress: int
    status_text: str
    payload: dict[str, Any]
    created_at: float
    updated_at: float
    expires_at: float
    cancel_event: threading.Event = field(default_factory=threading.Event)
    pause_event: threading.Event = field(default_factory=threading.Event)
    work_dir: Optional[str] = None
    filename: Optional[str] = None
    mime_type: Optional[str] = None
    file_size_bytes: Optional[int] = None
    downloaded_bytes: Optional[int] = None
    total_bytes: Optional[int] = None
    speed_bytes_per_sec: Optional[float] = None
    eta_seconds: Optional[int] = None
    file_path: Optional[str] = None
    error: Optional[dict[str, Optional[str]]] = None

    def snapshot(self) -> dict[str, Any]:
        download_url = (
            f"/api/v1/media/engine/jobs/{self.id}/file" if self.status == "completed" else None
        )
        return {
            "job_id": self.id,
            "status": self.status,
            "stage": self.stage,
            "progress": self.progress,
            "status_text": self.status_text,
            "filename": self.filename,
            "mime_type": self.mime_type,
            "file_size_bytes": self.file_size_bytes,
            "downloaded_bytes": self.downloaded_bytes,
            "total_bytes": self.total_bytes,
            "speed_bytes_per_sec": self.speed_bytes_per_sec,
            "eta_seconds": self.eta_seconds,
            "error": self.error,
            "created_at": int(self.created_at),
            "updated_at": int(self.updated_at),
            "expires_at": int(self.expires_at),
            "download_url": download_url,
        }


def _remove_tree(path: Optional[str]) -> None:
    if not path:
        return
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.isfile(path):
            os.unlink(path)
    except OSError:
        logger.warning("Failed to clean up job file.")


def _remove_job_output(file_path: Optional[str]) -> None:
    if not file_path:
        return
    parent = os.path.dirname(file_path)
    if parent and os.path.basename(parent).startswith("downly_job_"):
        _remove_tree(parent)
    else:
        _remove_tree(file_path)


class JobManager:
    """Thread-safe in-process manager for media extraction/download jobs."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.RLock()
        self._jobs: dict[str, DownloadJob] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=settings.max_concurrent_downloads,
            thread_name_prefix="downly-job",
        )
        self._closed = False

    # ------------------------------------------------------------------ helpers
    def _active_expiry(self, now: float) -> float:
        return now + max(self.settings.job_ttl_seconds * 4, 3600)

    def _cleanup_job_storage_locked(self, job: DownloadJob) -> None:
        work_dir = job.work_dir
        job.work_dir = None
        _remove_tree(work_dir)
        file_path = job.file_path
        if file_path:
            _remove_job_output(file_path)
            if job.status == "completed":
                _remove_tree(os.path.dirname(file_path))

    def _sweep_locked(self, now: Optional[float] = None) -> None:
        now = now or time.time()
        expired_ids = [job_id for job_id, job in self._jobs.items() if job.expires_at <= now]
        for job_id in expired_ids:
            job = self._jobs.pop(job_id)
            if job.status in ACTIVE_STATUSES:
                job.cancel_event.set()
            self._cleanup_job_storage_locked(job)

    def _get_locked(self, job_id: str) -> DownloadJob:
        job = self._jobs.get(job_id)
        if job is None:
            raise DownlyError(
                "Download job was not found or has expired.",
                code="job_not_found",
                status_code=404,
                detail="Start a new download from the media result card.",
            )
        return job

    # ------------------------------------------------------------------ public API
    def create_job(self, token: str) -> dict[str, Any]:
        payload = ytdlp_engine.parse_and_validate_token(token, self.settings)
        return self.create_job_from_payload(payload)

    def create_job_from_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self._closed:
            raise DownlyError("Server is shutting down.", code="server_unavailable", status_code=503)
        now = time.time()
        with self._lock:
            self._sweep_locked(now)
            active_count = sum(1 for job in self._jobs.values() if job.status in ACTIVE_STATUSES)
            if active_count >= self.settings.max_active_jobs:
                raise DownlyError(
                    "The download queue is full. Please try again in a moment.",
                    code="server_busy",
                    status_code=429,
                    detail=f"Maximum {self.settings.max_active_jobs} active download jobs are allowed.",
                )
            job = DownloadJob(
                id=secrets.token_urlsafe(18),
                status="queued",
                stage="queued",
                progress=0,
                status_text="Queued for download…",
                payload=dict(payload),
                created_at=now,
                updated_at=now,
                expires_at=self._active_expiry(now),
            )
            self._jobs[job.id] = job
        try:
            self._executor.submit(self._run_job, job)
        except RuntimeError as exc:  # executor already shut down
            with self._lock:
                self._jobs.pop(job.id, None)
            raise DownlyError("Server is shutting down.", code="server_unavailable", status_code=503) from exc
        return job.snapshot()

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            self._sweep_locked()
            return self._get_locked(job_id).snapshot()

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            self._sweep_locked(now)
            job = self._get_locked(job_id)
            if job.status in TERMINAL_STATUSES:
                return job.snapshot()
            job.cancel_event.set()
            job.status = "cancelled"
            job.stage = "cancelled"
            job.status_text = "Download cancelled."
            job.updated_at = now
            job.expires_at = now + self.settings.job_ttl_seconds
            job.speed_bytes_per_sec = None
            job.eta_seconds = None
            self._cleanup_job_storage_locked(job)
            job.file_path = None
            return job.snapshot()

    def pause_job(self, job_id: str) -> dict[str, Any]:
        """Ask an active job to pause; the worker acknowledges asynchronously."""
        now = time.time()
        with self._lock:
            self._sweep_locked(now)
            job = self._get_locked(job_id)
            if job.status == "paused":
                return job.snapshot()
            if job.status in TERMINAL_STATUSES:
                raise DownlyError(
                    "This download job has already finished.",
                    code="job_not_active",
                    status_code=409,
                )
            job.pause_event.set()
            job.status_text = "Pausing download…"
            job.updated_at = now
            job.speed_bytes_per_sec = None
            job.eta_seconds = None
            return job.snapshot()

    def resume_job(self, job_id: str) -> dict[str, Any]:
        """Resume a paused job, reusing its preserved partial files."""
        if self._closed:
            raise DownlyError("Server is shutting down.", code="server_unavailable", status_code=503)
        now = time.time()
        with self._lock:
            self._sweep_locked(now)
            job = self._get_locked(job_id)
            if job.status != "paused":
                raise DownlyError(
                    "This download job is not paused.",
                    code="job_not_paused",
                    status_code=409,
                    detail=f"Current job status: {job.status}.",
                )
            payload = dict(job.payload)
            if int(payload.get("exp", 0)) < int(now):
                raise DownlyError(
                    "Download link expired. Fetch the media again to refresh download links.",
                    code="download_token_expired",
                    status_code=410,
                )
            ytdlp_engine.validate_download_payload(payload)
            active_count = sum(1 for other in self._jobs.values() if other.status in ACTIVE_STATUSES)
            if active_count >= self.settings.max_active_jobs:
                raise DownlyError(
                    "The download queue is full. Please try again in a moment.",
                    code="server_busy",
                    status_code=429,
                    detail=f"Maximum {self.settings.max_active_jobs} active download jobs are allowed.",
                )
            job.pause_event.clear()
            job.status = "queued"
            job.stage = "queued"
            job.status_text = "Resuming download…"
            job.error = None
            job.speed_bytes_per_sec = None
            job.eta_seconds = None
            job.updated_at = now
            job.expires_at = self._active_expiry(now)
            snapshot = job.snapshot()
        try:
            self._executor.submit(self._run_job, job)
        except RuntimeError as exc:  # executor already shut down
            with self._lock:
                if job.status == "queued":
                    job.status = "paused"
                    job.stage = "paused"
                    job.status_text = "Download paused."
            raise DownlyError("Server is shutting down.", code="server_unavailable", status_code=503) from exc
        return snapshot

    def retry_job(self, job_id: str) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            self._sweep_locked(now)
            job = self._get_locked(job_id)
            if job.status in ACTIVE_STATUSES or job.status == "paused":
                raise DownlyError(
                    "This download job is still in progress.",
                    code="job_active",
                    status_code=409,
                )
            payload = dict(job.payload)
            if int(payload.get("exp", 0)) < int(now):
                raise DownlyError(
                    "Download link expired. Fetch the media again to refresh download links.",
                    code="download_token_expired",
                    status_code=410,
                )
            ytdlp_engine.validate_download_payload(payload)
        return self.create_job_from_payload(payload)

    def get_file(self, job_id: str) -> tuple[dict[str, Any], str]:
        with self._lock:
            self._sweep_locked()
            job = self._get_locked(job_id)
            if job.status == "paused":
                raise DownlyError(
                    "Download is paused. Resume it to finish.",
                    code="job_paused",
                    status_code=409,
                )
            if job.status in ACTIVE_STATUSES:
                raise DownlyError(
                    "Download is not ready yet.",
                    code="job_not_ready",
                    status_code=409,
                    detail=f"Current job status: {job.status}.",
                )
            if job.status == "cancelled":
                raise DownlyError("Download job was cancelled.", code="job_cancelled", status_code=410)
            if job.status == "failed" or job.error:
                message = (job.error or {}).get("message") or "Download job failed."
                raise DownlyError(
                    message,
                    code=(job.error or {}).get("code") or "job_failed",
                    status_code=409,
                    detail=(job.error or {}).get("detail"),
                )
            if not job.file_path or not os.path.isfile(job.file_path):
                raise DownlyError(
                    "Downloaded file is no longer available. Start the download again.",
                    code="job_file_expired",
                    status_code=410,
                )
            return job.snapshot(), job.file_path

    def cleanup_after_delivery(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.pop(job_id, None)
            if job is not None:
                self._cleanup_job_storage_locked(job)

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            for job in self._jobs.values():
                if job.status in ACTIVE_STATUSES:
                    job.cancel_event.set()
            jobs = list(self._jobs.values())
            self._jobs.clear()
            for job in jobs:
                self._cleanup_job_storage_locked(job)
        self._executor.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------------ worker
    def _run_job(self, job: DownloadJob) -> None:
        try:
            with self._lock:
                if job.cancel_event.is_set():
                    return
                if job.pause_event.is_set():
                    job.status = "paused"
                    job.stage = "paused"
                    job.status_text = "Download paused."
                    job.speed_bytes_per_sec = None
                    job.eta_seconds = None
                    job.updated_at = time.time()
                    job.expires_at = self._active_expiry(time.time())
                    return
                job.status = "running"
                job.stage = "starting"
                job.progress = max(job.progress, 4)
                job.status_text = (
                    "Resuming download…"
                    if job.work_dir
                    else "Extracting media information…"
                )
                job.updated_at = time.time()

            def on_progress(info: dict[str, Any]) -> None:
                with self._lock:
                    if job.cancel_event.is_set() or job.pause_event.is_set():
                        return
                    stage = info.get("stage")
                    if isinstance(stage, str) and stage:
                        job.stage = stage
                    percent = info.get("progress")
                    if isinstance(percent, (int, float)):
                        job.progress = max(job.progress, min(99, int(percent)))
                    text = info.get("status_text")
                    if isinstance(text, str) and text:
                        job.status_text = text
                    for key in ("downloaded_bytes", "total_bytes", "speed_bytes_per_sec", "eta_seconds"):
                        if key in info:
                            value = info[key]
                            if key == "eta_seconds" and isinstance(value, (int, float)):
                                # yt-dlp reports a fractional ETA; keep the public status schema stable.
                                value = max(0, int(round(value)))
                            setattr(job, key, value)
                    job.updated_at = time.time()

            try:
                file_path, filename, mime_type = ytdlp_engine.download_from_payload(
                    job.payload,
                    self.settings,
                    progress_callback=on_progress,
                    cancel_event=job.cancel_event,
                    pause_event=job.pause_event,
                    work_dir=job.work_dir,
                )
            except DownloadPausedError as exc:
                paused_dir = exc.work_dir or job.work_dir
                with self._lock:
                    if job.cancel_event.is_set() or job.status == "cancelled":
                        _remove_tree(paused_dir)
                        return
                    job.work_dir = paused_dir
                    job.status = "paused"
                    job.stage = "paused"
                    job.status_text = "Download paused."
                    job.speed_bytes_per_sec = None
                    job.eta_seconds = None
                    job.updated_at = time.time()
                    job.expires_at = self._active_expiry(time.time())
                return
            except DownloadCancelledError:
                with self._lock:
                    work_dir = job.work_dir
                    job.work_dir = None
                    if job.status != "cancelled":
                        job.status = "cancelled"
                        job.stage = "cancelled"
                        job.status_text = "Download cancelled."
                        job.speed_bytes_per_sec = None
                        job.eta_seconds = None
                        job.updated_at = time.time()
                        job.expires_at = time.time() + self.settings.job_ttl_seconds
                        _remove_tree(work_dir)
                return
            except DownlyError as exc:
                with self._lock:
                    work_dir = job.work_dir
                    job.work_dir = None
                    _remove_tree(work_dir)
                    if job.cancel_event.is_set() or job.status == "cancelled":
                        return
                    job.status = "failed"
                    job.stage = "failed"
                    job.progress = max(job.progress, 0)
                    job.status_text = exc.message
                    job.error = {"code": exc.code, "message": exc.message, "detail": exc.detail}
                    job.speed_bytes_per_sec = None
                    job.eta_seconds = None
                    job.updated_at = time.time()
                    job.expires_at = time.time() + self.settings.job_ttl_seconds
                logger.info("Download job failed: code=%s message=%s", exc.code, exc.message)
                return
            except Exception as exc:  # pragma: no cover - defensive
                logger.exception("Unexpected error in download job %s", job.id)
                with self._lock:
                    work_dir = job.work_dir
                    job.work_dir = None
                    _remove_tree(work_dir)
                    if job.cancel_event.is_set() or job.status == "cancelled":
                        return
                    job.status = "failed"
                    job.stage = "failed"
                    job.status_text = "Unexpected server error while downloading media."
                    job.error = {
                        "code": "internal_error",
                        "message": "Unexpected server error while downloading media.",
                        "detail": type(exc).__name__,
                    }
                    job.speed_bytes_per_sec = None
                    job.eta_seconds = None
                    job.updated_at = time.time()
                    job.expires_at = time.time() + self.settings.job_ttl_seconds
                return

            with self._lock:
                if job.cancel_event.is_set() or job.status == "cancelled":
                    _remove_job_output(file_path)
                    return
                try:
                    size = os.path.getsize(file_path)
                except OSError:
                    size = 0
                now = time.time()
                job.file_path = file_path
                job.work_dir = None
                job.filename = filename
                job.mime_type = mime_type
                job.file_size_bytes = size
                job.total_bytes = size
                job.downloaded_bytes = size
                job.speed_bytes_per_sec = None
                job.eta_seconds = 0
                job.progress = 100
                job.stage = "completed"
                job.status = "completed"
                job.status_text = "Download ready."
                job.updated_at = now
                job.expires_at = now + self.settings.job_ttl_seconds
        except Exception:  # pragma: no cover - defensive
            logger.exception("Job manager worker crashed for job %s", job.id)
            with self._lock:
                job.status = "failed"
                job.error = {
                    "code": "internal_error",
                    "message": "Unexpected server error while downloading media.",
                    "detail": "Job worker crashed.",
                }
                job.updated_at = time.time()
