"""Behavioural tests for HostService: normalization, lifecycle and safety."""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from downly_host import service as service_module
from downly_host.errors import HostError
from downly_host.service import HostService, _normalize_error, _safe_timestamp
from downly_host.store import DownloadStore

TOKEN = "eyJmb28iOiJiYXIifQ." + "A" * 43
JOB_ID = "AbCdEf12_-"


def snapshot(job_id: str = JOB_ID, status: str = "running", progress: float = 10, **overrides):
    data = {
        "job_id": job_id,
        "status": status,
        "stage": "downloading",
        "progress": progress,
        "status_text": "Downloading media",
        "filename": "clip.mp4",
        "mime_type": "video/mp4",
        "file_size_bytes": 1000,
        "downloaded_bytes": 100,
        "total_bytes": 1000,
        "speed_bytes_per_sec": 50.5,
        "eta_seconds": 18,
        "error": None,
        "created_at": 1767225600,
        "updated_at": 1767225601,
        "path": "C:\\Users\\someone\\secret\\clip.mp4",
        "download_url": "https://internal.example/signed",
    }
    data.update(overrides)
    return data


def library_entry(**overrides):
    data = {
        "id": "6811ba061f785af5",
        "filename": "clip.mp4",
        "title": "My video",
        "platform": "youtube",
        "mime_type": "video/mp4",
        "size_bytes": 1000,
        "saved_at": 1767225700,
        "path": "C:\\Users\\someone\\DOWNLY\\clip.mp4",
        "thumbnail_path": "C:\\Users\\someone\\thumb.jpg",
    }
    data.update(overrides)
    return data


class FakeEngine:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.status_payload = {
            "installed": True,
            "running": True,
            "version": "1.4.1",
            "engine": {
                "yt_dlp": True,
                "ffmpeg": True,
                "ffprobe": True,
                "js_runtime": "node",
                "ffmpeg_path": "C:\\secret\\ffmpeg.exe",
                "js_runtime_path": "C:\\secret\\node.exe",
            },
            "path": "C:\\secret",
        }
        self.status_error: Exception | None = None
        self.inspect_result: object = {"title": "Clip", "platform": "youtube", "formats": []}
        self.inspect_error: Exception | None = None
        self.create_result: object = snapshot()
        self.create_error: Exception | None = None
        self.jobs: dict[str, object] = {}
        self.actions: dict[str, object] = {}
        self.save_results: list[object] = [library_entry()]
        self.save_error: Exception | None = None
        self.entry_error: Exception | None = None
        self.folder_error: Exception | None = None

    def _record(self, name: str, *args, **kwargs) -> None:
        self.calls.append((name, args, kwargs))

    def names(self) -> list[str]:
        return [call[0] for call in self.calls]

    def status(self):
        self._record("status")
        if self.status_error is not None:
            raise self.status_error
        return copy.deepcopy(self.status_payload)

    def start_desktop(self):
        self._record("start_desktop")
        if self.status_error is not None:
            raise self.status_error
        return copy.deepcopy(self.status_payload)

    def inspect_media(self, url: str):
        self._record("inspect_media", url)
        if self.inspect_error is not None:
            raise self.inspect_error
        return copy.deepcopy(self.inspect_result)

    def create_job(self, token: str):
        self._record("create_job", token)
        if self.create_error is not None:
            raise self.create_error
        return copy.deepcopy(self.create_result)

    def get_job(self, job_id: str, *, auto_start: bool = False):
        self._record("get_job", job_id, auto_start=auto_start)
        result = self.jobs.get(job_id)
        if isinstance(result, Exception):
            raise result
        if result is None:
            raise HostError("job_not_found", "Unknown job.")
        return copy.deepcopy(result)

    def _action(self, name: str, job_id: str):
        self._record(name, job_id)
        result = self.actions.get(name)
        if isinstance(result, Exception):
            raise result
        if result is None:
            raise AssertionError(f"unexpected engine call {name}")
        return copy.deepcopy(result)

    def pause_job(self, job_id: str):
        return self._action("pause_job", job_id)

    def resume_job(self, job_id: str):
        return self._action("resume_job", job_id)

    def cancel_job(self, job_id: str):
        return self._action("cancel_job", job_id)

    def retry_job(self, job_id: str):
        return self._action("retry_job", job_id)

    def save_job(self, job_id: str, title: str, platform: str):
        self._record("save_job", job_id, title, platform)
        if self.save_error is not None:
            raise self.save_error
        if not self.save_results:
            raise AssertionError("no save result configured")
        result = self.save_results.pop(0) if len(self.save_results) > 1 else self.save_results[0]
        if isinstance(result, Exception):
            raise result
        return copy.deepcopy(result)

    def open_entry(self, entry_id: str):
        self._record("open_entry", entry_id)
        if self.entry_error is not None:
            raise self.entry_error
        return {"opened": True}

    def reveal_entry(self, entry_id: str):
        self._record("reveal_entry", entry_id)
        if self.entry_error is not None:
            raise self.entry_error
        return {"revealed": True}

    def open_folder(self):
        self._record("open_folder")
        if self.folder_error is not None:
            raise self.folder_error
        return {"opened": True}


@pytest.fixture()
def env(tmp_path):
    engine = FakeEngine()
    store = DownloadStore(tmp_path / "downloads.json", tmp_path / "downloads.lock")
    service = HostService(engine=engine, store=store)
    return service, engine, store


def test_get_status_sanitizes_desktop_and_counts_jobs(env, monkeypatch):
    service, engine, store = env
    store.put({"job_id": "jobactive1", "status": "running", "created_ts": 1.0, "title": "Active"})
    store.put({"job_id": "jobpaused2", "status": "paused", "created_ts": 2.0})
    store.put({"job_id": "jobinactive", "status": "completed", "saved": {"id": "f1"}, "created_ts": 3.0})

    result = service.execute("get_status", {})
    assert result["host"] == {"name": "com.downly.engine", "version": "1.0.0", "protocol_version": 1}
    assert result["desktop"] == {
        "installed": True,
        "running": True,
        "version": "1.4.1",
        "engine": {"yt_dlp": True, "ffmpeg": True, "ffprobe": True, "js_runtime": "node"},
    }
    assert result["downloads"] == {"active": 2, "recorded": 3}
    assert "secret" not in str(result)


def test_get_status_handles_missing_runtime_and_installed_lookup(env, monkeypatch):
    service, engine, _ = env
    engine.status_error = HostError("desktop_not_running", "No runtime")
    monkeypatch.setattr(service_module, "find_desktop_exe", lambda: None)
    result = service.execute("get_status", {})
    assert result["desktop"] == {"installed": False, "running": False, "version": None}

    monkeypatch.setattr(service_module, "find_desktop_exe", lambda: "C:\\Program Files\\Downly\\DOWNLY.exe")
    result = service.execute("get_status", {})
    assert result["desktop"] == {"installed": True, "running": False, "version": None}


def test_get_status_strips_unknown_engine_runtime_values(env):
    service, engine, _ = env
    engine.status_payload["engine"]["js_runtime"] = "powershell"
    engine.status_payload["engine"]["extra"] = "ignored"
    result = service.execute("get_status", {})
    assert result["desktop"]["engine"]["js_runtime"] is None
    assert set(result["desktop"]["engine"]) == {"yt_dlp", "ffmpeg", "ffprobe", "js_runtime"}


def test_start_desktop_returns_status_payload(env):
    service, engine, _ = env
    result = service.execute("start_desktop", {})
    assert "start_desktop" in engine.names()
    assert result["desktop"]["running"] is True
    assert result["host"]["name"] == "com.downly.engine"


def test_inspect_media_normalizes_real_formats_and_strips_unknown_fields(env):
    service, engine, _ = env
    engine.inspect_result = {
        "platform": "youtube",
        "title": "  Me at the zoo\n",
        "creator_name": "jawed",
        "thumbnail_url": "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg",
        "duration_seconds": 19,
        "download_capability": "available",
        "formats": [
            {
                "id": "best",
                "label": "Best quality (up to 1080p)",
                "format": "MP4",
                "quality": "Best",
                "mime_type": "video/mp4",
                "file_size_bytes": 545677,
                "downloadable": True,
                "download_token": TOKEN,
                "source_note": "Merged MP4",
                "url": "https://internal.example/secret",
                "path": "C:\\secret\\file.mp4",
            },
            {
                "id": "audio_mp3",
                "label": "Audio (MP3)",
                "format": "mp3",
                "quality": "192 kbps",
                "file_size_bytes": None,
                "downloadable": True,
                "download_token": None,
                "source_note": "Requires FFmpeg",
            },
            {
                "id": "bad id!",
                "label": "Invalid",
                "format": "mp4",
                "downloadable": True,
                "download_token": TOKEN,
            },
            "not a format",
        ],
        "extra_secret": "C:\\secret",
    }
    result = service.execute("inspect_media", {"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"})
    assert result["platform"] == "youtube"
    assert result["platform_display_name"] == "YouTube"
    assert result["title"] == "Me at the zoo"
    assert result["thumbnail_url"].startswith("https://i.ytimg.com/")
    assert result["duration_seconds"] == 19
    assert result["download_capability"] == "available"
    assert "extra_secret" not in result
    assert "path" not in str(result) and "secret" not in str(result)
    assert [fmt["id"] for fmt in result["formats"]] == ["best", "audio_mp3"]

    best, audio = result["formats"]
    assert best["format"] == "mp4"
    assert best["file_size_bytes"] == 545677
    assert best["downloadable"] is True
    assert best["download_token"] == TOKEN
    assert best["source_note"] == "Merged MP4"
    assert set(best) == {
        "id",
        "label",
        "format",
        "quality",
        "mime_type",
        "file_size_bytes",
        "downloadable",
        "download_token",
        "source_note",
    }
    assert "url" not in best and "path" not in best

    # A format without a valid signed token can never be started.
    assert audio["downloadable"] is False
    assert audio["download_token"] is None
    assert audio["file_size_bytes"] is None


def test_inspect_media_limits_and_fallbacks(env):
    service, engine, _ = env
    many = [
        {"id": f"height_{i:03d}", "label": f"q{i}", "format": "mp4", "downloadable": True, "download_token": TOKEN}
        for i in range(25)
    ]
    engine.inspect_result = {
        "platform": "unknown-platform",
        "title": "",
        "formats": many,
        "thumbnail_url": "javascript:alert(1)",
        "creator_url": "file:///C:/secret",
        "original_url": "https://evil.example/x",
        "canonical_url": "https://www.instagram.com/reel/CxYz12AbC/",
        "embed_url": "https://evil.example/embed",
        "authorized_alternative_url": "https://evil.example/open",
        "authorized_alternative_label": "Open on Instagram",
        "formats": many,
    }
    result = service.execute("inspect_media", {"url": "https://www.instagram.com/reel/CxYz12AbC/"})
    assert len(result["formats"]) == 16
    assert result["platform"] == "instagram"
    assert result["platform_display_name"] == "Instagram"
    assert result["title"] == "Media"
    assert result["thumbnail_url"] is None
    assert result["creator_url"] is None
    assert result["original_url"] == "https://www.instagram.com/reel/CxYz12AbC/"
    assert result["canonical_url"] == "https://www.instagram.com/reel/CxYz12AbC/"
    assert result["embed_url"] is None
    assert result["authorized_alternative_url"] is None
    assert result["authorized_alternative_label"] == "Open on Instagram"
    assert result["media_id"] is None
    assert result["formats"][0]["id"] == "height_000"


def test_inspect_media_keeps_platform_urls_and_drops_off_platform_links(env):
    service, engine, _ = env
    engine.inspect_result = {
        "platform": "youtube",
        "title": "Clip",
        "creator_url": "https://www.youtube.com/@creator",
        "canonical_url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        "embed_url": "https://www.youtube.com/embed/jNQXAC9IVRw",
        "authorized_alternative_url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        "thumbnail_url": "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg",
        "formats": [],
    }
    result = service.execute("inspect_media", {"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"})
    assert result["creator_url"] == "https://www.youtube.com/@creator"
    assert result["canonical_url"] == "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    assert result["embed_url"] == "https://www.youtube.com/embed/jNQXAC9IVRw"
    assert result["authorized_alternative_url"] == "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    assert result["thumbnail_url"] == "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg"

    # Same-platform-looking host spoofing and script URLs are rejected.
    engine.inspect_result["creator_url"] = "https://www.youtube.com.evil.example/@creator"
    engine.inspect_result["thumbnail_url"] = "https://evil.example/thumb.jpg"
    engine.inspect_result["authorized_alternative_url"] = "javascript:alert(1)"
    result = service.execute("inspect_media", {"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"})
    assert result["creator_url"] is None
    # Thumbnails legitimately live on CDN hosts, so plain http(s) is kept.
    assert result["thumbnail_url"] == "https://evil.example/thumb.jpg"
    assert result["authorized_alternative_url"] is None


def test_inspect_media_rejects_invalid_backend_payloads(env):
    service, engine, _ = env
    engine.inspect_result = ["not", "a", "dict"]
    with pytest.raises(HostError) as excinfo:
        service.execute("inspect_media", {"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"})
    assert excinfo.value.code == "backend_error"


def test_start_download_tracks_job_and_returns_public_record(env):
    service, engine, store = env
    engine.create_result = snapshot(status="running", progress=4, stage="starting", status_text="Starting", downloaded_bytes=None)
    result = service.execute(
        "start_download",
        {
            "token": TOKEN,
            "format": "mp4",
            "format_label": "Up to 720p",
            "title": "My clip",
            "platform": "youtube",
        },
    )
    assert engine.calls[0] == ("create_job", (TOKEN,), {})
    assert result["job_id"] == JOB_ID
    assert result["title"] == "My clip"
    assert result["platform"] == "youtube"
    assert result["format"] == "mp4"
    assert result["format_label"] == "Up to 720p"
    assert result["status"] == "running"
    assert result["stage"] == "starting"
    assert result["progress"] == 4
    assert result["saved"] is None
    assert result["save_error"] is None
    assert result["created_at"] == "2026-01-01T00:00:00Z"
    assert result["updated_at"] == "2026-01-01T00:00:01Z"
    assert "path" not in result and "secret" not in str(result)
    assert set(result) == {
        "job_id",
        "title",
        "platform",
        "format",
        "format_label",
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
        "saved",
        "save_error",
        "created_at",
        "updated_at",
    }
    stored = store.get(JOB_ID)
    assert stored["status"] == "running"
    assert stored["title"] == "My clip"


def test_start_download_defaults_and_duplicate_guard(env):
    service, engine, _ = env
    result = service.execute("start_download", {"token": TOKEN, "platform": "bogus"})
    assert result["title"] == "Downloaded media"
    assert result["platform"] == "unknown"
    assert result["format"] == ""

    with pytest.raises(HostError) as excinfo:
        service.execute("start_download", {"token": TOKEN})
    assert excinfo.value.code == "duplicate_job"


def test_start_download_rejects_bad_backend_snapshots(env):
    service, engine, store = env
    engine.create_result = snapshot(status="weird")
    with pytest.raises(HostError) as excinfo:
        service.execute("start_download", {"token": TOKEN})
    assert excinfo.value.code == "backend_error"

    engine.create_result = snapshot(job_id="bad id")
    with pytest.raises(HostError) as excinfo:
        service.execute("start_download", {"token": TOKEN})
    assert excinfo.value.code == "backend_error"
    assert store.count() == 0


def test_get_download_status_polls_active_job_and_reports_progress(env):
    service, engine, store = env
    store.put(
        {
            "job_id": JOB_ID,
            "title": "My clip",
            "platform": "youtube",
            "format": "mp4",
            "format_label": "Up to 720p",
            "status": "queued",
            "saved": None,
            "save_error": None,
            "created_ts": 10.0,
            "updated_ts": 10.0,
        }
    )
    engine.jobs[JOB_ID] = snapshot(
        progress=42.5,
        downloaded_bytes=425,
        total_bytes=1000,
        speed_bytes_per_sec=123.456,
        eta_seconds=9.9,
        status_text="Downloading media from YouTube",
        updated_at=None,
    )
    result = service.execute("get_download_status", {"job_id": JOB_ID})
    assert engine.calls[-1] == ("get_job", (JOB_ID,), {"auto_start": True})
    assert result["status"] == "running"
    assert result["progress"] == 42.5
    assert result["downloaded_bytes"] == 425
    assert result["total_bytes"] == 1000
    assert result["speed_bytes_per_sec"] == 123.46
    assert result["eta_seconds"] == 9.9
    assert result["title"] == "My clip"
    assert result["format_label"] == "Up to 720p"
    assert "path" not in result


def test_get_download_status_returns_terminal_records_without_polling(env):
    service, engine, store = env
    for job_id, status in (("jobfailed1", "failed"), ("jobcancel2", "cancelled")):
        store.put(
            {
                "job_id": job_id,
                "title": "x",
                "platform": "youtube",
                "status": status,
                "error": {"code": "download_failed", "message": "Network broke"},
                "saved": None,
                "save_error": None,
                "created_ts": 1.0,
                "updated_ts": 1.0,
            }
        )
    failed = service.execute("get_download_status", {"job_id": "jobfailed1"})
    assert failed["status"] == "failed"
    assert failed["error"] == {"code": "download_failed", "message": "Network broke"}
    cancelled = service.execute("get_download_status", {"job_id": "jobcancel2"})
    assert cancelled["status"] == "cancelled"
    assert engine.calls == []


def test_get_download_status_marks_expired_jobs_failed(env):
    service, engine, store = env
    store.put({"job_id": JOB_ID, "status": "running", "title": "x", "platform": "youtube", "created_ts": 1.0})
    engine.jobs[JOB_ID] = HostError("job_not_found", "Gone", http_status=404)
    result = service.execute("get_download_status", {"job_id": JOB_ID})
    assert result["status"] == "failed"
    assert result["error"]["code"] == "job_expired"
    assert result["speed_bytes_per_sec"] is None
    assert result["eta_seconds"] is None
    assert store.get(JOB_ID)["status"] == "failed"
    # Subsequent calls are terminal and do not poll the engine again.
    again = service.execute("get_download_status", {"job_id": JOB_ID})
    assert again["status"] == "failed"
    assert len([call for call in engine.calls if call[0] == "get_job"]) == 1

    store.put({"job_id": "jobhttp404", "status": "queued", "created_ts": 2.0})
    engine.jobs["jobhttp404"] = HostError("weird", "Not found", http_status=404)
    assert service.execute("get_download_status", {"job_id": "jobhttp404"})["error"]["code"] == "job_expired"

    store.put({"job_id": "joberror12", "status": "queued", "created_ts": 3.0})
    engine.jobs["joberror12"] = HostError("desktop_unreachable", "Down")
    with pytest.raises(HostError) as excinfo:
        service.execute("get_download_status", {"job_id": "joberror12"})
    assert excinfo.value.code == "desktop_unreachable"
    assert store.get("joberror12")["status"] == "queued"

    with pytest.raises(HostError) as excinfo:
        service.execute("get_download_status", {"job_id": "unknown12"})
    assert excinfo.value.code == "job_not_found"


def test_completed_job_is_saved_automatically_and_only_once(env):
    service, engine, store = env
    store.put({"job_id": JOB_ID, "status": "running", "title": "My video", "platform": "youtube", "created_ts": 1.0})
    engine.jobs[JOB_ID] = snapshot(status="completed", progress=100, stage="completed", status_text="Done")

    result = service.execute("get_download_status", {"job_id": JOB_ID})
    assert engine.names() == ["get_job", "save_job"]
    assert engine.calls[1] == ("save_job", (JOB_ID, "My video", "youtube"), {})
    assert result["status"] == "completed"
    assert result["progress"] == 100
    assert result["saved"] == {
        "id": "6811ba061f785af5",
        "filename": "clip.mp4",
        "title": "My video",
        "platform": "youtube",
        "mime_type": "video/mp4",
        "size_bytes": 1000,
        "saved_at": "2026-01-01T00:01:40Z",
    }
    assert "path" not in result["saved"]
    assert "secret" not in str(result)
    assert result["save_error"] is None
    assert result["status_text"] == "Saved to the DOWNLY folder."
    assert result["updated_at"].endswith("Z")

    # Later status calls are served from the store without touching the engine.
    calls_after_first = len(engine.calls)
    again = service.execute("get_download_status", {"job_id": JOB_ID})
    assert len(engine.calls) == calls_after_first
    assert again["saved"]["id"] == "6811ba061f785af5"


def test_save_failure_is_reported_and_transient_failures_are_retried(env):
    service, engine, store = env
    store.put({"job_id": JOB_ID, "status": "running", "title": "My video", "platform": "youtube", "created_ts": 1.0})
    engine.jobs[JOB_ID] = snapshot(status="completed", progress=100)
    engine.save_error = HostError("desktop_unreachable", "Could not reach DOWNLY Desktop on this PC.")

    result = service.execute("get_download_status", {"job_id": JOB_ID})
    assert result["status"] == "completed"
    assert result["saved"] is None
    assert result["save_error"]["code"] == "desktop_unreachable"
    assert "saved" not in str(result["save_error"])
    assert result["status_text"] == "Download complete, but it could not be moved to the DOWNLY folder."

    # Transient errors are retried on the next status refresh.
    engine.save_error = None
    engine.save_results = [library_entry()]
    retried = service.execute("get_download_status", {"job_id": JOB_ID})
    assert retried["saved"]["id"] == "6811ba061f785af5"
    assert retried["save_error"] is None
    assert len([call for call in engine.calls if call[0] == "save_job"]) == 2


def test_non_transient_save_failure_is_not_retried(env):
    service, engine, store = env
    store.put({"job_id": JOB_ID, "status": "running", "title": "My video", "platform": "youtube", "created_ts": 1.0})
    engine.jobs[JOB_ID] = snapshot(status="completed", progress=100)
    engine.save_error = HostError("file_not_ready", "Not ready")
    first = service.execute("get_download_status", {"job_id": JOB_ID})
    assert first["save_error"]["code"] == "file_not_ready"
    second = service.execute("get_download_status", {"job_id": JOB_ID})
    assert second["save_error"]["code"] == "file_not_ready"
    assert len([call for call in engine.calls if call[0] == "save_job"]) == 1


def test_invalid_library_entry_is_rejected(env):
    service, engine, store = env
    store.put({"job_id": JOB_ID, "status": "running", "title": "My video", "platform": "youtube", "created_ts": 1.0})
    engine.jobs[JOB_ID] = snapshot(status="completed", progress=100)
    engine.save_results = [{"filename": "clip.mp4"}]
    result = service.execute("get_download_status", {"job_id": JOB_ID})
    assert result["saved"] is None
    assert result["save_error"]["code"] == "backend_error"


def test_pause_resume_cancel_update_active_jobs_and_reject_terminal_jobs(env):
    service, engine, store = env
    store.put({"job_id": JOB_ID, "status": "running", "title": "x", "platform": "youtube", "created_ts": 1.0})
    engine.actions["pause_job"] = snapshot(status="paused", speed_bytes_per_sec=None, eta_seconds=None)
    paused = service.execute("pause_download", {"job_id": JOB_ID})
    assert paused["status"] == "paused"
    assert paused["speed_bytes_per_sec"] is None
    assert store.get(JOB_ID)["status"] == "paused"

    engine.actions["resume_job"] = snapshot(status="running", progress=20)
    resumed = service.execute("resume_download", {"job_id": JOB_ID})
    assert resumed["status"] == "running"
    assert resumed["progress"] == 20

    engine.actions["cancel_job"] = snapshot(status="cancelled", progress=25)
    cancelled = service.execute("cancel_download", {"job_id": JOB_ID})
    assert cancelled["status"] == "cancelled"

    for op in ("pause_download", "resume_download", "cancel_download"):
        with pytest.raises(HostError) as excinfo:
            service.execute(op, {"job_id": JOB_ID})
        assert excinfo.value.code == "job_not_active"
    assert [call[0] for call in engine.calls] == ["pause_job", "resume_job", "cancel_job"]

    with pytest.raises(HostError) as excinfo:
        service.execute("pause_download", {"job_id": "unknown12"})
    assert excinfo.value.code == "job_not_found"


def test_pause_marks_job_expired_when_engine_lost_it(env):
    service, engine, store = env
    store.put({"job_id": JOB_ID, "status": "running", "created_ts": 1.0})
    engine.actions["pause_job"] = HostError("job_not_found", "Gone")
    result = service.execute("pause_download", {"job_id": JOB_ID})
    assert result["status"] == "failed"
    assert result["error"]["code"] == "job_expired"


def test_retry_download_creates_new_record_and_keeps_old_one(env):
    service, engine, store = env
    old = {
        "job_id": "oldjob1234",
        "title": "My video",
        "platform": "youtube",
        "format": "mp4",
        "format_label": "Up to 720p",
        "status": "failed",
        "error": {"code": "download_failed", "message": "Boom"},
        "saved": None,
        "save_error": None,
        "created_ts": 1.0,
        "updated_ts": 2.0,
    }
    store.put(old)
    engine.actions["retry_job"] = snapshot(job_id="newjob5678", status="queued", progress=0, error=None)
    result = service.execute("retry_download", {"job_id": "oldjob1234"})
    assert result["job_id"] == "newjob5678"
    assert result["status"] == "queued"
    assert result["progress"] == 0
    assert result["title"] == "My video"
    assert result["platform"] == "youtube"
    assert result["format"] == "mp4"
    assert result["format_label"] == "Up to 720p"
    assert result["error"] is None
    assert store.get("oldjob1234")["status"] == "failed"
    assert store.get("newjob5678")["retry_of"] == "oldjob1234"
    assert "retry_of" not in result

    # Retry with the same job id keeps working and records no retry_of.
    store.put({**old, "job_id": "samejob123"})
    engine.actions["retry_job"] = snapshot(job_id="samejob123", status="running", error=None)
    same = service.execute("retry_download", {"job_id": "samejob123"})
    assert same["job_id"] == "samejob123"
    assert store.get("samejob123").get("retry_of") is None


def test_retry_download_validation_and_lost_jobs(env):
    service, engine, store = env
    with pytest.raises(HostError) as excinfo:
        service.execute("retry_download", {"job_id": "unknown12"})
    assert excinfo.value.code == "job_not_found"

    store.put({"job_id": "running123", "status": "running", "created_ts": 1.0})
    store.put({"job_id": "donejob123", "status": "completed", "created_ts": 2.0})
    for job_id in ("running123", "donejob123"):
        with pytest.raises(HostError) as excinfo:
            service.execute("retry_download", {"job_id": job_id})
        assert excinfo.value.code == "job_not_retryable"

    store.put({"job_id": "lostjob123", "status": "cancelled", "created_ts": 3.0})
    engine.actions["retry_job"] = HostError("job_not_found", "Gone")
    with pytest.raises(HostError) as excinfo:
        service.execute("retry_download", {"job_id": "lostjob123"})
    assert excinfo.value.code == "job_not_found"
    assert store.get("lostjob123")["status"] == "failed"
    assert store.get("lostjob123")["error"]["code"] == "job_expired"


def test_history_returns_newest_public_records_with_limit(env):
    service, engine, store = env
    for index in range(4):
        store.put(
            {
                "job_id": f"job000000{index}",
                "title": f"Title {index}",
                "platform": "youtube",
                "status": "completed" if index % 2 == 0 else "running",
                "saved": library_entry() if index % 2 == 0 else None,
                "created_ts": float(100 + index),
                "updated_ts": float(100 + index),
                "internal_path": "C:\\secret",
            }
        )
    result = service.execute("get_download_history", {"limit": 3})
    assert result["limit"] == 3
    assert [item["job_id"] for item in result["items"]] == ["job0000003", "job0000002", "job0000001"]
    assert "internal_path" not in str(result)
    assert "secret" not in str(result)
    assert result["items"][1]["saved"]["id"] == "6811ba061f785af5"

    assert len(service.execute("get_download_history", {"limit": 30})["items"]) == 4
    assert engine.calls == []


def test_open_and_reveal_saved_files(env):
    service, engine, store = env
    store.put({"job_id": "active1234", "status": "running", "created_ts": 1.0})
    store.put({"job_id": "failed1234", "status": "failed", "created_ts": 2.0})
    store.put(
        {
            "job_id": "saved12345",
            "status": "completed",
            "saved": library_entry(),
            "created_ts": 3.0,
        }
    )

    with pytest.raises(HostError) as excinfo:
        service.execute("open_file", {"job_id": "unknown12"})
    assert excinfo.value.code == "job_not_found"
    with pytest.raises(HostError) as excinfo:
        service.execute("open_file", {"job_id": "active1234"})
    assert excinfo.value.code == "file_not_ready"
    with pytest.raises(HostError) as excinfo:
        service.execute("reveal_file", {"job_id": "failed1234"})
    assert excinfo.value.code == "file_not_available"

    opened = service.execute("open_file", {"job_id": "saved12345"})
    assert opened == {"opened": True, "filename": "clip.mp4"}
    revealed = service.execute("reveal_file", {"job_id": "saved12345"})
    assert revealed == {"revealed": True, "filename": "clip.mp4"}
    assert engine.calls == [
        ("open_entry", ("6811ba061f785af5",), {}),
        ("reveal_entry", ("6811ba061f785af5",), {}),
    ]

    engine.entry_error = HostError("job_file_expired", "The downloaded file is no longer available.")
    with pytest.raises(HostError) as excinfo:
        service.execute("open_file", {"job_id": "saved12345"})
    assert excinfo.value.code == "job_file_expired"


def test_open_downloads_folder(env):
    service, engine, _ = env
    assert service.execute("open_downloads_folder", {}) == {"opened": True}
    assert engine.names() == ["open_folder"]

    engine.folder_error = HostError("desktop_not_running", "Not running")
    with pytest.raises(HostError) as excinfo:
        service.execute("open_downloads_folder", {})
    assert excinfo.value.code == "desktop_not_running"


def test_execute_maps_unknown_ops_and_unexpected_errors(env):
    service, engine, _ = env
    with pytest.raises(HostError) as excinfo:
        service.execute("does_not_exist", {})
    assert excinfo.value.code == "unsupported_operation"

    engine.status_error = RuntimeError("C:\\secret exploded")
    with pytest.raises(HostError) as excinfo:
        service.execute("start_desktop", {})
    assert excinfo.value.code == "host_error"
    assert "secret" not in excinfo.value.message


def test_normalization_helpers_are_defensive():
    assert _normalize_error(None) is None
    assert _normalize_error("boom") == {"code": "download_failed", "message": "boom"}
    assert _normalize_error(42) == {"code": "download_failed", "message": "The download failed."}
    assert _normalize_error({"code": "Weird Code!!", "message": " M ", "detail": " d "}) == {
        "code": "weird_code",
        "message": "M",
        "detail": "d",
    }
    assert _normalize_error({"code": "", "message": ""}) == {
        "code": "download_failed",
        "message": "The download failed.",
    }

    parsed = datetime.strptime(_safe_timestamp(1767225600), "%Y-%m-%dT%H:%M:%SZ")
    assert parsed.year == 2026
    assert _safe_timestamp(None).endswith("Z")
    assert _safe_timestamp("2026-01-01T00:00:00Z") == "2026-01-01T00:00:00Z"
    assert _safe_timestamp(1767225600000).startswith("2026-")
