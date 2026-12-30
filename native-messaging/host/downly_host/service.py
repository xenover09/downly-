"""Operation handlers for the DOWNLY native messaging host.

Every operation maps onto the existing local DOWNLY engine API. The service
never invents media formats or status values: it normalizes real engine
responses, strips local filesystem paths, and persists small download records
so the browser can poll progress and offer Open file / Open folder actions.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlsplit

from .constants import (
    ACTIVE_STATUSES,
    HOST_NAME,
    HOST_VERSION,
    PROTOCOL_VERSION,
    SUPPORTED_PLATFORMS,
    TERMINAL_STATUSES,
)
from .engine import EngineClient, find_desktop_exe
from .errors import HostError, clean_text
from .hostlog import log_event
from .protocol import FORMAT_RE, JOB_ID_RE, TOKEN_RE
from .store import DownloadStore
from .urls import platform_for_url

JOB_STATUSES = frozenset({"queued", "running", "paused", "completed", "failed", "cancelled"})
TRANSIENT_SAVE_ERRORS = frozenset(
    {
        "desktop_unreachable",
        "desktop_not_running",
        "desktop_start_failed",
        "backend_error",
        "server_busy",
        "rate_limited",
    }
)
_ENTRY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PLATFORM_DISPLAY = dict(SUPPORTED_PLATFORMS)


def _iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_text(value: Any, max_length: int = 500) -> str:
    return clean_text(value, max_length)


def _optional_text(value: Any, max_length: int = 500) -> Optional[str]:
    text = _safe_text(value, max_length)
    return text or None


def _safe_url(value: Any, *, max_length: int = 2048) -> Optional[str]:
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate or len(candidate) > max_length:
        return None
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch.isspace() for ch in candidate):
        return None
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return candidate


def _platform_url(value: Any) -> Optional[str]:
    """Return only http(s) URLs pointing at a supported DOWNLY platform host."""
    candidate = _safe_url(value)
    if candidate is None or platform_for_url(candidate) is None:
        return None
    return candidate


def _number(value: Any, *, maximum: Optional[float] = None, integer: bool = False) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    number = float(value)
    if number < 0:
        return None
    if maximum is not None and number > maximum:
        number = maximum
    if integer:
        return int(number)
    return int(number) if number.is_integer() else round(number, 2)


def _normalize_error(value: Any) -> Optional[dict[str, Any]]:
    if value is None:
        return None
    if isinstance(value, str):
        text = _safe_text(value, 500)
        return {"code": "download_failed", "message": text or "The download failed."}
    if not isinstance(value, dict):
        return {"code": "download_failed", "message": "The download failed."}
    code = _safe_text(value.get("code"), 64) or "download_failed"
    code = re.sub(r"[^a-z0-9_]+", "_", code.lower()).strip("_") or "download_failed"
    message = _safe_text(value.get("message"), 500) or "The download failed."
    error: dict[str, Any] = {"code": code[:64], "message": message}
    detail = _optional_text(value.get("detail"), 400)
    if detail:
        error["detail"] = detail
    return error


def _optional_timestamp(value: Any) -> str:
    """Like _safe_timestamp, but keeps missing values empty instead of 'now'."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return _safe_timestamp(value)
    return _safe_text(value, 64)


def _safe_timestamp(value: Any) -> str:
    """Convert an epoch-seconds (or ISO) timestamp to an ISO-8601 UTC string."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        try:
            seconds = float(value)
            if seconds > 1e12:
                seconds /= 1000.0
            return datetime.fromtimestamp(seconds, tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        except (OverflowError, OSError, ValueError):
            return _iso_now()
    text = _safe_text(value, 64)
    return text or _iso_now()


def _normalize_library_entry(entry: Any) -> Optional[dict[str, Any]]:
    if not isinstance(entry, dict):
        return None
    entry_id = entry.get("id")
    if not isinstance(entry_id, str) or not _ENTRY_ID_RE.match(entry_id):
        return None
    filename = _safe_text(entry.get("filename"), 255)
    if not filename:
        return None
    return {
        "id": entry_id,
        "filename": filename,
        "title": _safe_text(entry.get("title"), 240) or "Downloaded media",
        "platform": _safe_text(entry.get("platform"), 24).lower() or "unknown",
        "mime_type": _safe_text(entry.get("mime_type"), 100) or "application/octet-stream",
        "size_bytes": _number(entry.get("size_bytes"), integer=True) or 0,
        "saved_at": _safe_timestamp(entry.get("saved_at")),
    }


def _normalize_snapshot(job: Any, *, fallback_job_id: Optional[str] = None) -> dict[str, Any]:
    if not isinstance(job, dict):
        raise HostError("backend_error", "DOWNLY returned an invalid download status.")
    job_id = job.get("job_id") or fallback_job_id
    if not isinstance(job_id, str) or not JOB_ID_RE.match(job_id):
        raise HostError("backend_error", "DOWNLY returned an invalid download job id.")
    status = job.get("status")
    if status not in JOB_STATUSES:
        raise HostError("backend_error", "DOWNLY returned an unknown download status.")
    progress = _number(job.get("progress"), maximum=100) or 0
    error = _normalize_error(job.get("error")) if status == "failed" else None
    return {
        "job_id": job_id,
        "status": status,
        "stage": _safe_text(job.get("stage"), 40),
        "progress": progress,
        "status_text": _safe_text(job.get("status_text"), 240),
        "filename": _safe_text(job.get("filename"), 255),
        "mime_type": _safe_text(job.get("mime_type"), 100),
        "file_size_bytes": _number(job.get("file_size_bytes"), integer=True),
        "downloaded_bytes": _number(job.get("downloaded_bytes"), integer=True),
        "total_bytes": _number(job.get("total_bytes"), integer=True),
        "speed_bytes_per_sec": _number(job.get("speed_bytes_per_sec")),
        "eta_seconds": _number(job.get("eta_seconds")),
        "error": error,
        "created_at": _optional_timestamp(job.get("created_at")),
        "updated_at": _optional_timestamp(job.get("updated_at")),
    }


def _normalize_format(item: Any) -> Optional[dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    format_id = _safe_text(item.get("id"), 40)
    if not format_id or not FORMAT_RE.match(format_id.lower()):
        return None
    token = item.get("download_token")
    token_valid = isinstance(token, str) and bool(TOKEN_RE.match(token))
    downloadable = bool(item.get("downloadable")) and token_valid
    normalized: dict[str, Any] = {
        "id": format_id,
        "label": _safe_text(item.get("label"), 80) or format_id,
        "format": _safe_text(item.get("format"), 16).lower() or "file",
        "quality": _safe_text(item.get("quality"), 40) or None,
        "mime_type": _safe_text(item.get("mime_type"), 100) or "application/octet-stream",
        "file_size_bytes": _number(item.get("file_size_bytes"), integer=True),
        "downloadable": downloadable,
        "download_token": token if downloadable else None,
        "source_note": _optional_text(item.get("source_note"), 300),
    }
    return normalized


def _normalize_inspect(raw: Any, url: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise HostError("backend_error", "DOWNLY returned an invalid media inspection result.")
    platform = _safe_text(raw.get("platform"), 24).lower()
    if platform not in SUPPORTED_PLATFORMS:
        platform = platform_for_url(url) or "unknown"
    raw_formats = raw.get("formats")
    formats: list[dict[str, Any]] = []
    if isinstance(raw_formats, list):
        for item in raw_formats[:16]:
            normalized = _normalize_format(item)
            if normalized:
                formats.append(normalized)
    return {
        "platform": platform,
        "platform_display_name": _safe_text(raw.get("platform_display_name"), 60)
        or _PLATFORM_DISPLAY.get(platform, "Media"),
        "original_url": _platform_url(raw.get("original_url")) or url,
        "canonical_url": _platform_url(raw.get("canonical_url")),
        "media_id": _optional_text(raw.get("media_id"), 128),
        "title": _safe_text(raw.get("title"), 240) or "Media",
        "creator_name": _optional_text(raw.get("creator_name"), 120),
        "creator_url": _platform_url(raw.get("creator_url")),
        "thumbnail_url": _safe_url(raw.get("thumbnail_url")),
        "embed_url": _platform_url(raw.get("embed_url")),
        "duration_seconds": _number(raw.get("duration_seconds")),
        "duration_formatted": _optional_text(raw.get("duration_formatted"), 32),
        "media_type": _optional_text(raw.get("media_type"), 32),
        "formats": formats,
        "download_capability": _optional_text(raw.get("download_capability"), 40),
        "limitation_reason": _optional_text(raw.get("limitation_reason"), 500),
        "authorized_alternative_label": _optional_text(raw.get("authorized_alternative_label"), 120),
        "authorized_alternative_url": _platform_url(raw.get("authorized_alternative_url")),
        "metadata_source": _optional_text(raw.get("metadata_source"), 60),
    }


def _public_record(record: dict[str, Any]) -> dict[str, Any]:
    saved = record.get("saved") if isinstance(record.get("saved"), dict) else None
    return {
        "job_id": record.get("job_id"),
        "title": _safe_text(record.get("title"), 240) or "Downloaded media",
        "platform": _safe_text(record.get("platform"), 24).lower() or "unknown",
        "format": _safe_text(record.get("format"), 16),
        "format_label": _safe_text(record.get("format_label"), 80),
        "status": record.get("status") if record.get("status") in JOB_STATUSES else "failed",
        "stage": _safe_text(record.get("stage"), 40),
        "progress": _number(record.get("progress"), maximum=100) or 0,
        "status_text": _safe_text(record.get("status_text"), 240),
        "filename": _safe_text(record.get("filename"), 255),
        "mime_type": _safe_text(record.get("mime_type"), 100),
        "file_size_bytes": _number(record.get("file_size_bytes"), integer=True),
        "downloaded_bytes": _number(record.get("downloaded_bytes"), integer=True),
        "total_bytes": _number(record.get("total_bytes"), integer=True),
        "speed_bytes_per_sec": _number(record.get("speed_bytes_per_sec")),
        "eta_seconds": _number(record.get("eta_seconds")),
        "error": _normalize_error(record.get("error")) if record.get("error") else None,
        "saved": saved,
        "save_error": _normalize_error(record.get("save_error")) if record.get("save_error") else None,
        "created_at": _safe_text(record.get("created_at"), 64),
        "updated_at": _safe_text(record.get("updated_at"), 64),
    }


def _merge_snapshot(record: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    merged = dict(record)
    for key in (
        "status",
        "stage",
        "progress",
        "status_text",
        "filename",
        "mime_type",
        "file_size_bytes",
        "downloaded_bytes",
        "total_bytes",
        "speed_bytes_per_sec",
        "eta_seconds",
        "error",
        "created_at",
        "updated_at",
    ):
        value = snapshot.get(key)
        if key in ("filename", "mime_type", "stage", "status_text", "created_at", "updated_at") and not value:
            # Keep useful metadata from the create-job snapshot when a later
            # response leaves a display field empty.
            if key in ("filename", "mime_type") and merged.get(key):
                continue
        merged[key] = value
    # A completed record must not lose the terminal-save bookkeeping.
    merged["saved"] = record.get("saved")
    merged["save_error"] = record.get("save_error")
    # Do not keep stale partial-download errors once a job moved on.
    if merged.get("status") != "failed":
        merged["error"] = None
    merged["created_ts"] = float(record.get("created_ts") or time.time())
    merged["updated_ts"] = time.time()
    return merged


class HostService:
    def __init__(self, engine: Optional[EngineClient] = None, store: Optional[DownloadStore] = None) -> None:
        self.engine = engine or EngineClient()
        self.store = store or DownloadStore()

    # ------------------------------------------------------------------ RPC
    def execute(self, op: str, params: dict[str, Any]) -> Any:
        handler = getattr(self, f"op_{op}", None)
        if handler is None:
            raise HostError("unsupported_operation", "Unsupported operation.")
        try:
            return handler(params)
        except HostError as exc:
            log_event(f"op={op} failed code={exc.code} status={exc.http_status}")
            raise
        except Exception as exc:  # pragma: no cover - defensive boundary
            log_event(f"op={op} crashed error={type(exc).__name__}")
            raise HostError("host_error", "The DOWNLY helper could not complete the request.") from exc

    # ------------------------------------------------------------- handlers
    def op_get_status(self, _params: dict[str, Any]) -> dict[str, Any]:
        return self._status_payload()

    def op_start_desktop(self, _params: dict[str, Any]) -> dict[str, Any]:
        self.engine.start_desktop()
        return self._status_payload()

    def _status_payload(self) -> dict[str, Any]:
        desktop = self._safe_desktop_status()
        active = 0
        total = 0
        try:
            for record in self.store.list(250):
                total += 1
                if record.get("status") in ACTIVE_STATUSES and not record.get("saved"):
                    active += 1
        except OSError:
            pass
        return {
            "host": {
                "name": HOST_NAME,
                "version": HOST_VERSION,
                "protocol_version": PROTOCOL_VERSION,
            },
            "desktop": desktop,
            "downloads": {"active": active, "recorded": total},
        }

    def _safe_desktop_status(self) -> dict[str, Any]:
        try:
            raw = self.engine.status()
        except HostError:
            raw = None
        if not isinstance(raw, dict):
            installed = False
            try:
                installed = find_desktop_exe() is not None
            except OSError:
                pass
            return {"installed": installed, "running": False, "version": None}
        result: dict[str, Any] = {
            "installed": bool(raw.get("installed")),
            "running": bool(raw.get("running")),
            "version": _optional_text(raw.get("version"), 32),
        }
        engine = raw.get("engine")
        if isinstance(engine, dict):
            runtime = engine.get("js_runtime")
            result["engine"] = {
                "yt_dlp": bool(engine.get("yt_dlp")),
                "ffmpeg": bool(engine.get("ffmpeg")),
                "ffprobe": bool(engine.get("ffprobe")),
                "js_runtime": runtime if runtime in ("node", "deno", "bun") else None,
            }
        return result

    def op_inspect_media(self, params: dict[str, Any]) -> dict[str, Any]:
        url = params["url"]
        raw = self.engine.inspect_media(url)
        return _normalize_inspect(raw, url)

    def op_start_download(self, params: dict[str, Any]) -> dict[str, Any]:
        job = self.engine.create_job(params["token"])
        snapshot = _normalize_snapshot(job)
        job_id = snapshot["job_id"]
        if self.store.get(job_id) is not None:
            raise HostError("duplicate_job", "This download job is already being tracked.")
        platform = params.get("platform") or "unknown"
        if platform not in SUPPORTED_PLATFORMS:
            platform = "unknown"
        record: dict[str, Any] = {
            "job_id": job_id,
            "title": params.get("title") or "Downloaded media",
            "platform": platform,
            "format": params.get("format") or "",
            "format_label": params.get("format_label") or "",
            "saved": None,
            "save_error": None,
            "created_ts": time.time(),
            "updated_ts": time.time(),
        }
        record = _merge_snapshot(record, snapshot)
        record["error"] = snapshot.get("error")
        self.store.put(record)
        return _public_record(record)

    def op_get_download_status(self, params: dict[str, Any]) -> dict[str, Any]:
        job_id = params["job_id"]
        record = self.store.get(job_id)
        if record is None:
            raise HostError("job_not_found", "This download is not tracked by DOWNLY.")
        status = record.get("status")
        if status == "completed":
            if record.get("saved"):
                return _public_record(record)
            save_error = record.get("save_error")
            if save_error:
                code = save_error.get("code") if isinstance(save_error, dict) else ""
                if code not in TRANSIENT_SAVE_ERRORS:
                    return _public_record(record)
            return self._finalize_completed(record)
        if status in ("failed", "cancelled"):
            return _public_record(record)

        try:
            job = self.engine.get_job(job_id, auto_start=True)
        except HostError as exc:
            if exc.code in ("job_not_found", "job_expired") or exc.http_status == 404:
                return self._mark_expired(job_id)
            raise
        snapshot = _normalize_snapshot(job, fallback_job_id=job_id)
        record = _merge_snapshot(record, snapshot)
        if record["status"] == "completed":
            record["save_error"] = None
            self.store.put(record)
            return self._finalize_completed(record)
        self.store.put(record)
        return _public_record(record)

    def _mark_expired(self, job_id: str, *, include_inactive: bool = False) -> dict[str, Any]:
        def update(current: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
            if current is None:
                return None
            updated = dict(current)
            status = updated.get("status")
            eligible = status in ACTIVE_STATUSES or (include_inactive and status in ("failed", "cancelled"))
            if eligible:
                updated["status"] = "failed"
                updated["stage"] = "failed"
                updated["status_text"] = "Download is no longer available."
                updated["error"] = {
                    "code": "job_expired",
                    "message": "This download was lost when DOWNLY Desktop restarted. Start it again from the page.",
                }
                updated["speed_bytes_per_sec"] = None
                updated["eta_seconds"] = None
                updated["updated_ts"] = time.time()
                updated["updated_at"] = _iso_now()
            return updated

        updated = self.store.update(job_id, update)
        if updated is None:
            raise HostError("job_not_found", "This download is no longer available.")
        return _public_record(updated)

    def _finalize_completed(self, record: dict[str, Any]) -> dict[str, Any]:
        job_id = record["job_id"]
        title = record.get("title") or "Downloaded media"
        platform = record.get("platform") or "unknown"
        try:
            entry = self.engine.save_job(job_id, title, platform)
            saved = _normalize_library_entry(entry)
            if saved is None:
                raise HostError("backend_error", "DOWNLY returned an invalid saved-file record.")
        except HostError as exc:
            error = _normalize_error(exc.to_dict()) or {"code": "save_failed", "message": exc.message}

            def set_error(current: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
                if current is None:
                    return None
                updated = dict(current)
                updated["save_error"] = error
                updated["updated_ts"] = time.time()
                if updated.get("status") == "completed":
                    updated["status_text"] = "Download complete, but it could not be moved to the DOWNLY folder."
                return updated

            updated = self.store.update(job_id, set_error) or dict(record)
            updated["save_error"] = error
            return _public_record(updated)

        def set_saved(current: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
            updated = dict(current or record)
            updated["saved"] = saved
            updated["save_error"] = None
            updated["status"] = "completed"
            updated["progress"] = 100
            updated["status_text"] = "Saved to the DOWNLY folder."
            updated["updated_ts"] = time.time()
            updated["updated_at"] = _iso_now()
            return updated

        updated = self.store.update(job_id, set_saved) or dict(record)
        updated["saved"] = saved
        updated["save_error"] = None
        return _public_record(updated)

    def _active_or_expired(self, job_id: str, call) -> dict[str, Any]:
        record = self.store.get(job_id)
        if record is None:
            raise HostError("job_not_found", "This download is not tracked by DOWNLY.")
        if record.get("status") in TERMINAL_STATUSES:
            raise HostError("job_not_active", "This download has already finished.")
        try:
            job = call(job_id)
        except HostError as exc:
            if exc.code in ("job_not_found", "job_expired") or exc.http_status == 404:
                return self._mark_expired(job_id)
            raise
        snapshot = _normalize_snapshot(job, fallback_job_id=job_id)
        record = _merge_snapshot(record, snapshot)
        self.store.put(record)
        return _public_record(record)

    def op_pause_download(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._active_or_expired(params["job_id"], self.engine.pause_job)

    def op_resume_download(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._active_or_expired(params["job_id"], self.engine.resume_job)

    def op_cancel_download(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._active_or_expired(params["job_id"], self.engine.cancel_job)

    def op_retry_download(self, params: dict[str, Any]) -> dict[str, Any]:
        job_id = params["job_id"]
        record = self.store.get(job_id)
        if record is None:
            raise HostError("job_not_found", "This download is not tracked by DOWNLY.")
        if record.get("status") not in ("failed", "cancelled"):
            raise HostError("job_not_retryable", "Only failed or cancelled downloads can be retried.")
        try:
            job = self.engine.retry_job(job_id)
        except HostError as exc:
            if exc.code in ("job_not_found", "job_expired") or exc.http_status == 404:
                # The desktop no longer knows this job (for example after a
                # restart). Reflect that on the old record before surfacing the
                # error so Recent downloads stops offering a broken Retry.
                self._mark_expired(job_id, include_inactive=True)
            raise
        snapshot = _normalize_snapshot(job)
        new_id = snapshot["job_id"]
        new_record: dict[str, Any] = {
            "job_id": new_id,
            "title": record.get("title") or "Downloaded media",
            "platform": record.get("platform") or "unknown",
            "format": record.get("format") or "",
            "format_label": record.get("format_label") or "",
            "saved": None,
            "save_error": None,
            "retry_of": job_id if new_id != job_id else None,
            "created_ts": time.time(),
            "updated_ts": time.time(),
        }
        new_record = _merge_snapshot(new_record, snapshot)
        new_record["error"] = None
        self.store.put(new_record)
        return _public_record(new_record)

    def op_get_download_history(self, params: dict[str, Any]) -> dict[str, Any]:
        limit = params.get("limit") or 30
        records = self.store.list(limit)
        return {
            "items": [_public_record(record) for record in records],
            "limit": limit,
        }

    def _saved_entry(self, job_id: str) -> dict[str, Any]:
        record = self.store.get(job_id)
        if record is None:
            raise HostError("job_not_found", "This download is not tracked by DOWNLY.")
        saved = record.get("saved")
        if not isinstance(saved, dict) or not saved.get("id"):
            if record.get("status") in ACTIVE_STATUSES:
                raise HostError("file_not_ready", "The download has not finished yet.")
            raise HostError(
                "file_not_available",
                "No saved file is available for this download yet.",
            )
        return saved

    def op_open_file(self, params: dict[str, Any]) -> dict[str, Any]:
        saved = self._saved_entry(params["job_id"])
        self.engine.open_entry(saved["id"])
        return {"opened": True, "filename": saved.get("filename") or ""}

    def op_reveal_file(self, params: dict[str, Any]) -> dict[str, Any]:
        saved = self._saved_entry(params["job_id"])
        self.engine.reveal_entry(saved["id"])
        return {"revealed": True, "filename": saved.get("filename") or ""}

    def op_open_downloads_folder(self, _params: dict[str, Any]) -> dict[str, Any]:
        self.engine.open_folder()
        return {"opened": True}
