from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import MediaUnavailableError
from app.main import create_app
from app.services import ytdlp_engine
from app.services.ytdlp_engine import (
    BEST_SELECTOR,
    DownloadCancelledError,
    DownloadPausedError,
    _sign_payload,
)

SECRET = "test-signing-secret-1234567890"


def make_client(**overrides) -> TestClient:
    defaults = dict(
        app_env="test",
        downly_signing_secret=SECRET,
        cors_origins="http://localhost:5173",
        rate_limit_requests=30,
        max_download_size_mb=5,
        max_concurrent_downloads=2,
    )
    defaults.update(overrides)
    settings = Settings(**defaults)
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    async_client = httpx.AsyncClient(transport=transport, follow_redirects=False)
    return TestClient(create_app(settings=settings, http_client=async_client, verify_dns=False))


def make_token(**payload_overrides) -> str:
    payload = {
        "url": "https://www.youtube.com/watch?v=abc123",
        "platform": "youtube",
        "selector": BEST_SELECTOR,
        "ext": "mp4",
        "title": "Job Fixture Video",
        "exp": int(time.time()) + 600,
    }
    payload.update(payload_overrides)
    return _sign_payload(payload, SECRET)


def wait_for_status(client: TestClient, job_id: str, statuses=None, timeout: float = 5.0) -> dict:
    statuses = statuses or {"completed", "failed", "cancelled"}
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        res = client.get(f"/api/v1/media/engine/jobs/{job_id}")
        assert res.status_code == 200, res.text
        last = res.json()
        if last["status"] in statuses:
            return last
        time.sleep(0.05)
    raise AssertionError(f"Job did not reach {statuses}; last status: {last}")


def test_job_create_progress_stream_file_and_cleanup(monkeypatch) -> None:
    created_paths: list[Path] = []

    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
        file_path = temp_dir / "media.mp4"
        file_path.write_bytes(b"real-job-video-bytes")
        created_paths.append(file_path)
        progress_callback({"stage": "downloading", "progress": 40, "status_text": "Downloading media…", "downloaded_bytes": 10, "total_bytes": 20})
        progress_callback({"stage": "processing", "progress": 92, "status_text": "Converting media with FFmpeg…"})
        return str(file_path), "Job_Fixture_Video.mp4", "video/mp4"

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)

    with make_client() as client:
        res = client.post("/api/v1/media/engine/jobs", json={"token": make_token()})
        assert res.status_code == 202, res.text
        job = res.json()
        assert job["status"] in ("queued", "running", "completed")
        job_id = job["job_id"]

        final = wait_for_status(client, job_id)
        assert final["status"] == "completed"
        assert final["progress"] == 100
        assert final["filename"] == "Job_Fixture_Video.mp4"
        assert final["mime_type"] == "video/mp4"
        assert final["file_size_bytes"] == len(b"real-job-video-bytes")
        assert final["download_url"] == f"/api/v1/media/engine/jobs/{job_id}/file"

        file_res = client.get(final["download_url"])
        assert file_res.status_code == 200
        assert file_res.content == b"real-job-video-bytes"
        assert file_res.headers["content-type"].startswith("video/mp4")
        assert 'filename="Job_Fixture_Video.mp4"' in file_res.headers["content-disposition"]

        # Job storage is cleaned up after delivery.
        assert not created_paths[0].exists()
        after = client.get(f"/api/v1/media/engine/jobs/{job_id}")
        assert after.status_code == 404
        assert after.json()["code"] == "job_not_found"


def test_failed_job_returns_diagnostics_and_supports_retry(monkeypatch) -> None:
    attempts = {"count": 0}

    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise MediaUnavailableError(
                "This media is private, unavailable, or requires an account.",
                detail="Platform denied access for anonymous requests.",
                status_code=403,
            )
        temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
        file_path = temp_dir / "media.mp4"
        file_path.write_bytes(b"retry-success")
        return str(file_path), "Retry_Success.mp4", "video/mp4"

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)

    with make_client() as client:
        created = client.post("/api/v1/media/engine/jobs", json={"token": make_token()}).json()
        failed = wait_for_status(client, created["job_id"])
        assert failed["status"] == "failed"
        assert failed["error"]["code"] == "media_unavailable"
        assert failed["error"]["message"] == "This media is private, unavailable, or requires an account."
        assert failed["error"]["detail"] == "Platform denied access for anonymous requests."

        not_ready = client.get(f"/api/v1/media/engine/jobs/{created['job_id']}/file")
        assert not_ready.status_code == 409
        assert not_ready.json()["code"] == "media_unavailable"

        retried = client.post(f"/api/v1/media/engine/jobs/{created['job_id']}/retry")
        assert retried.status_code == 202, retried.text
        new_job_id = retried.json()["job_id"]
        assert new_job_id != created["job_id"]

        completed = wait_for_status(client, new_job_id)
        assert completed["status"] == "completed"
        file_res = client.get(completed["download_url"])
        assert file_res.status_code == 200
        assert file_res.content == b"retry-success"


def test_job_cancellation_stops_worker(monkeypatch) -> None:
    started = threading.Event()
    observed_cancel = threading.Event()

    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        progress_callback({"stage": "downloading", "progress": 25, "status_text": "Downloading media…"})
        started.set()
        for _ in range(100):
            if cancel_event is not None and cancel_event.is_set():
                observed_cancel.set()
                raise DownloadCancelledError()
            time.sleep(0.02)
        raise AssertionError("Download was not cancelled in time")

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)

    with make_client() as client:
        created = client.post("/api/v1/media/engine/jobs", json={"token": make_token()}).json()
        job_id = created["job_id"]
        assert started.wait(timeout=3)
        running = wait_for_status(client, job_id, statuses={"running"})
        assert running["progress"] >= 25

        cancelled = client.delete(f"/api/v1/media/engine/jobs/{job_id}")
        assert cancelled.status_code == 200
        body = cancelled.json()
        assert body["status"] == "cancelled"
        assert body["status_text"] == "Download cancelled."
        assert observed_cancel.wait(timeout=3)

        file_res = client.get(f"/api/v1/media/engine/jobs/{job_id}/file")
        assert file_res.status_code == 410
        assert file_res.json()["code"] == "job_cancelled"


def test_job_rejects_invalid_expired_or_unknown_tokens_and_jobs() -> None:
    with make_client() as client:
        bad_sig = client.post("/api/v1/media/engine/jobs", json={"token": "aaaaaaaaaaaa.bbbbbbbbbbbb"})
        assert bad_sig.status_code == 403
        assert bad_sig.json()["code"] == "invalid_download_token"

        expired = client.post("/api/v1/media/engine/jobs", json={"token": make_token(exp=int(time.time()) - 5)})
        assert expired.status_code == 410
        assert expired.json()["code"] == "download_token_expired"

        unsupported = client.post(
            "/api/v1/media/engine/jobs",
            json={"token": make_token(url="https://vimeo.com/12345", platform="youtube")},
        )
        assert unsupported.status_code == 422
        assert unsupported.json()["code"] == "unsupported_platform"

        missing = client.get("/api/v1/media/engine/jobs/does-not-exist")
        assert missing.status_code == 404
        assert missing.json()["code"] == "job_not_found"

        missing_cancel = client.delete("/api/v1/media/engine/jobs/does-not-exist")
        assert missing_cancel.status_code == 404


def test_job_status_polling_is_not_rate_limited(monkeypatch) -> None:
    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        time.sleep(0.15)
        temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
        file_path = temp_dir / "media.mp4"
        file_path.write_bytes(b"x")
        return str(file_path), "x.mp4", "video/mp4"

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)

    with make_client(rate_limit_requests=1, rate_limit_window_seconds=60) as client:
        created = client.post("/api/v1/media/engine/jobs", json={"token": make_token()})
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        # Many polls would exceed the 1-request limit if they were counted.
        for _ in range(5):
            poll = client.get(f"/api/v1/media/engine/jobs/{job_id}")
            assert poll.status_code == 200
        final = wait_for_status(client, job_id)
        assert final["status"] == "completed"
        file_res = client.get(final["download_url"])
        assert file_res.status_code == 200
        assert file_res.content == b"x"


def test_job_pause_and_resume_preserves_partial_files(monkeypatch) -> None:
    state: dict = {"calls": 0, "work_dirs": [], "part_exists_on_resume": False}
    first_started = threading.Event()

    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        state["calls"] += 1
        if state["calls"] == 1:
            temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
            state["work_dirs"].append(temp_dir)
            part = temp_dir / "media.mp4.part"
            part.write_bytes(b"partial-bytes")
            progress_callback(
                {
                    "stage": "downloading",
                    "progress": 35,
                    "status_text": "Downloading media...",
                    "downloaded_bytes": 13,
                    "total_bytes": 40,
                }
            )
            first_started.set()
            for _ in range(200):
                if pause_event is not None and pause_event.is_set():
                    raise DownloadPausedError(str(temp_dir))
                time.sleep(0.02)
            raise AssertionError("Pause was not observed in time")
        assert work_dir is not None
        resumed_dir = Path(work_dir)
        state["work_dirs"].append(resumed_dir)
        part = resumed_dir / "media.mp4.part"
        state["part_exists_on_resume"] = part.is_file() and part.read_bytes() == b"partial-bytes"
        out = resumed_dir / "media.mp4"
        out.write_bytes(b"completed-after-resume")
        return str(out), "Resumed.mp4", "video/mp4"

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)

    with make_client() as client:
        created = client.post("/api/v1/media/engine/jobs", json={"token": make_token()})
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        assert first_started.wait(timeout=3)

        pause_res = client.post(f"/api/v1/media/engine/jobs/{job_id}/pause")
        assert pause_res.status_code == 202, pause_res.text
        paused = wait_for_status(client, job_id, statuses={"paused"})
        assert paused["status_text"] == "Download paused."
        assert paused["download_url"] is None
        assert state["work_dirs"][0].is_dir()

        blocked = client.get(f"/api/v1/media/engine/jobs/{job_id}/file")
        assert blocked.status_code == 409
        assert blocked.json()["code"] == "job_paused"

        res = client.post(f"/api/v1/media/engine/jobs/{job_id}/resume")
        assert res.status_code == 202, res.text
        assert res.json()["status"] in ("queued", "running", "completed")

        completed = wait_for_status(client, job_id)
        assert completed["status"] == "completed"
        assert state["calls"] == 2
        assert state["part_exists_on_resume"] is True
        assert state["work_dirs"][0] == state["work_dirs"][1]
        file_res = client.get(completed["download_url"])
        assert file_res.status_code == 200
        assert file_res.content == b"completed-after-resume"


def test_cancel_paused_job_removes_preserved_work_dir(monkeypatch) -> None:
    started = threading.Event()
    state: dict = {}

    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
        state["work_dir"] = temp_dir
        (temp_dir / "media.mp4.part").write_bytes(b"partial")
        started.set()
        for _ in range(200):
            if pause_event is not None and pause_event.is_set():
                raise DownloadPausedError(str(temp_dir))
            time.sleep(0.02)
        raise AssertionError("Pause was not observed in time")

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)

    with make_client() as client:
        created = client.post("/api/v1/media/engine/jobs", json={"token": make_token()}).json()
        job_id = created["job_id"]
        assert started.wait(timeout=3)
        assert client.post(f"/api/v1/media/engine/jobs/{job_id}/pause").status_code == 202
        wait_for_status(client, job_id, statuses={"paused"})
        assert state["work_dir"].is_dir()

        cancelled = client.delete(f"/api/v1/media/engine/jobs/{job_id}")
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert not state["work_dir"].exists()

        resume = client.post(f"/api/v1/media/engine/jobs/{job_id}/resume")
        assert resume.status_code == 409
        assert resume.json()["code"] == "job_not_paused"


def test_pause_and_resume_reject_invalid_job_states(monkeypatch) -> None:
    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
        out = temp_dir / "media.mp4"
        out.write_bytes(b"done")
        return str(out), "Done.mp4", "video/mp4"

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)

    with make_client() as client:
        created = client.post("/api/v1/media/engine/jobs", json={"token": make_token()}).json()
        job_id = created["job_id"]
        assert wait_for_status(client, job_id)["status"] == "completed"
        pause = client.post(f"/api/v1/media/engine/jobs/{job_id}/pause")
        assert pause.status_code == 409
        assert pause.json()["code"] == "job_not_active"
        resume = client.post(f"/api/v1/media/engine/jobs/{job_id}/resume")
        assert resume.status_code == 409
        assert resume.json()["code"] == "job_not_paused"

        missing = client.post("/api/v1/media/engine/jobs/does-not-exist/pause")
        assert missing.status_code == 404


def test_job_status_accepts_fractional_eta_from_ytdlp(monkeypatch) -> None:
    """yt-dlp reports ETA as a float; polling must not fail with a validation error."""
    release = threading.Event()

    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        progress_callback(
            {
                "stage": "downloading",
                "progress": 30,
                "status_text": "Downloading media from Pinterest...",
                "downloaded_bytes": 1024,
                "total_bytes": 4096,
                "speed_bytes_per_sec": 454.5,
                "eta_seconds": 22.54802745588973,
            }
        )
        release.wait(timeout=5)
        temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
        file_path = temp_dir / "media.mp4"
        file_path.write_bytes(b"fractional-eta-bytes")
        return str(file_path), "Fractional_Eta.mp4", "video/mp4"

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)

    with make_client() as client:
        created = client.post("/api/v1/media/engine/jobs", json={"token": make_token()})
        assert created.status_code == 202
        job_id = created.json()["job_id"]

        running = wait_for_status(client, job_id, statuses={"running"}, timeout=3.0)
        deadline = time.time() + 3.0
        while running.get("eta_seconds") is None and time.time() < deadline:
            poll = client.get(f"/api/v1/media/engine/jobs/{job_id}")
            assert poll.status_code == 200, poll.text
            running = poll.json()
            time.sleep(0.03)
        assert running["status"] == "running"
        assert running["eta_seconds"] == 23

        release.set()
        final = wait_for_status(client, job_id)
        assert final["status"] == "completed"
        assert final["eta_seconds"] == 0