from __future__ import annotations

import tempfile
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services import desktop_library, ytdlp_engine
from app.services.ytdlp_engine import BEST_SELECTOR, _sign_payload

SECRET = "library-test-signing-secret-1234567890"


def make_settings(tmp_path: Path, **overrides) -> Settings:
    defaults = dict(
        app_env="test",
        downly_signing_secret=SECRET,
        cors_origins="http://localhost:5173",
        rate_limit_requests=1000,
        max_download_size_mb=5,
        max_concurrent_downloads=2,
        desktop_mode=True,
        downloads_dir=str(tmp_path / "DOWNLY Downloads"),
        library_data_dir=str(tmp_path / "data"),
    )
    defaults.update(overrides)
    return Settings(**defaults)


def make_client(tmp_path: Path, **overrides) -> TestClient:
    settings = make_settings(tmp_path, **overrides)
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    async_client = httpx.AsyncClient(transport=transport, follow_redirects=False)
    return TestClient(create_app(settings=settings, http_client=async_client, verify_dns=False))


def make_token(**payload_overrides) -> str:
    payload = {
        "url": "https://www.youtube.com/watch?v=abc123",
        "platform": "youtube",
        "selector": BEST_SELECTOR,
        "ext": "mp4",
        "title": "Library Fixture Video",
        "exp": int(time.time()) + 600,
    }
    payload.update(payload_overrides)
    return _sign_payload(payload, SECRET)


def wait_for_status(client: TestClient, job_id: str, statuses=None, timeout: float = 5.0) -> dict:
    statuses = statuses or {"completed", "failed", "cancelled"}
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        res = client.get(f"/api/v1/media/engine/jobs/{job_id}")
        assert res.status_code == 200, res.text
        last = res.json()
        if last["status"] in statuses:
            return last
        time.sleep(0.05)
    raise AssertionError(f"Job did not reach {statuses}; last status: {last}")


def install_fake_downloader(monkeypatch, filename: str = "Sample Clip.mp4", content: bytes = b"video-bytes"):
    created_paths: list[Path] = []

    def fake_download(payload, settings, *, progress_callback=None, cancel_event=None, pause_event=None, work_dir=None):
        temp_dir = Path(tempfile.mkdtemp(prefix="downly_job_"))
        file_path = temp_dir / filename
        file_path.write_bytes(content)
        created_paths.append(file_path)
        return str(file_path), filename, "video/mp4"

    monkeypatch.setattr(ytdlp_engine, "download_from_payload", fake_download)
    return created_paths


def create_completed_job(client: TestClient) -> tuple[str, str]:
    res = client.post("/api/v1/media/engine/jobs", json={"token": make_token()})
    assert res.status_code == 202, res.text
    job = wait_for_status(client, res.json()["job_id"])
    assert job["status"] == "completed"
    return job["job_id"], job["filename"]


def test_save_job_to_library_list_actions_and_delete(tmp_path: Path, monkeypatch) -> None:
    created_paths = install_fake_downloader(monkeypatch)
    opened: list[Path] = []
    revealed: list[Path] = []
    monkeypatch.setattr(desktop_library, "_open_local_path", lambda path: opened.append(path))
    monkeypatch.setattr(desktop_library, "_reveal_local_path", lambda path: revealed.append(path))

    with make_client(tmp_path) as client:
        job_id, filename = create_completed_job(client)
        save = client.post(
            f"/api/v1/media/engine/jobs/{job_id}/save",
            json={"title": "Sample Clip", "platform": "youtube"},
        )
        assert save.status_code == 200, save.text
        entry = save.json()
        assert entry["filename"] == filename
        assert entry["title"] == "Sample Clip"
        assert entry["platform"] == "youtube"
        assert entry["mime_type"] == "video/mp4"
        assert entry["size_bytes"] == len(b"video-bytes")

        saved_path = Path(entry["path"])
        assert saved_path.is_file()
        assert saved_path.parent == tmp_path / "DOWNLY Downloads"
        assert saved_path.read_bytes() == b"video-bytes"
        # The temporary job directory was cleaned up after moving the file.
        assert not created_paths[0].exists()

        listing = client.get("/api/v1/desktop/library")
        assert listing.status_code == 200, listing.text
        body = listing.json()
        assert body["downloads_dir"] == str(tmp_path / "DOWNLY Downloads")
        assert len(body["entries"]) == 1
        assert body["entries"][0]["id"] == entry["id"]
        assert body["total_bytes"] == len(b"video-bytes")

        open_res = client.post(f"/api/v1/desktop/library/{entry['id']}/open")
        assert open_res.status_code == 200, open_res.text
        reveal_res = client.post(f"/api/v1/desktop/library/{entry['id']}/reveal")
        assert reveal_res.status_code == 200, reveal_res.text
        folder_res = client.post("/api/v1/desktop/library/open-folder")
        assert folder_res.status_code == 200, folder_res.text
        assert opened == [saved_path, tmp_path / "DOWNLY Downloads"]
        assert revealed == [saved_path]

        deleted = client.delete(f"/api/v1/desktop/library/{entry['id']}")
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted"] is True
        assert not saved_path.exists()
        assert client.get("/api/v1/desktop/library").json()["entries"] == []


def test_library_avoids_overwriting_duplicate_filenames_and_prunes_missing_files(tmp_path: Path, monkeypatch) -> None:
    install_fake_downloader(monkeypatch, filename="Same Name.mp4")

    with make_client(tmp_path) as client:
        job_one, _ = create_completed_job(client)
        first = client.post(f"/api/v1/media/engine/jobs/{job_one}/save", json={"title": "First"}).json()
        job_two, _ = create_completed_job(client)
        second = client.post(f"/api/v1/media/engine/jobs/{job_two}/save", json={"title": "Second"}).json()

        assert first["filename"] == "Same Name.mp4"
        assert second["filename"] == "Same Name (2).mp4"
        entries = client.get("/api/v1/desktop/library").json()["entries"]
        assert [item["filename"] for item in entries] == ["Same Name (2).mp4", "Same Name.mp4"]

        # Deleting a file outside the app (e.g. in Explorer) prunes it from the list.
        Path(first["path"]).unlink()
        remaining = client.get("/api/v1/desktop/library").json()["entries"]
        assert [item["filename"] for item in remaining] == ["Same Name (2).mp4"]


def test_library_endpoints_are_blocked_on_remote_production_servers(tmp_path: Path) -> None:
    with make_client(tmp_path, app_env="production", desktop_mode=False, enable_engine_api=True) as client:
        res = client.get("/api/v1/desktop/library")
        assert res.status_code == 403
        assert res.json()["code"] == "desktop_only"
        save = client.post("/api/v1/media/engine/jobs/missing/save", json={})
        assert save.status_code == 403
        choose = client.post("/api/v1/desktop/library/choose-folder")
        assert choose.status_code == 403
        folder = client.post("/api/v1/desktop/library/folder", json={"path": str(tmp_path / "Elsewhere")})
        assert folder.status_code == 403


def test_user_can_choose_custom_downloads_folder_and_choice_persists(tmp_path: Path, monkeypatch) -> None:
    picked = tmp_path / "My Videos" / "Saved Clips"
    monkeypatch.setattr(
        desktop_library,
        "_pick_folder_windows",
        lambda initial, title="": str(picked),
    )
    install_fake_downloader(monkeypatch, filename="Chosen.mp4", content=b"chosen-bytes")

    with make_client(tmp_path) as client:
        res = client.post("/api/v1/desktop/library/choose-folder")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["selected"] is True
        assert body["changed"] is True
        assert body["downloads_dir"] == str(picked.resolve())
        assert (tmp_path / "data" / "preferences.json").is_file()

        job_id, _ = create_completed_job(client)
        saved = client.post(
            f"/api/v1/media/engine/jobs/{job_id}/save",
            json={"title": "Chosen Clip", "platform": "youtube"},
        )
        assert saved.status_code == 200, saved.text
        saved_path = Path(saved.json()["path"])
        assert saved_path.parent == picked.resolve()
        assert saved_path.read_bytes() == b"chosen-bytes"

    # A fresh app instance (simulating an app restart) keeps the chosen folder.
    with make_client(tmp_path) as client:
        listing = client.get("/api/v1/desktop/library").json()
        assert listing["downloads_dir"] == str(picked.resolve())
        assert [item["filename"] for item in listing["entries"]] == ["Chosen.mp4"]


def test_folder_picker_cancel_keeps_current_downloads_folder(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(desktop_library, "_pick_folder_windows", lambda initial, title="": None)
    with make_client(tmp_path) as client:
        res = client.post("/api/v1/desktop/library/choose-folder")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["selected"] is False
        assert body["changed"] is False
        assert body["downloads_dir"] == str(tmp_path / "DOWNLY Downloads")


def test_set_downloads_folder_endpoint_validates_and_creates_folder(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        not_dir = tmp_path / "note.txt"
        not_dir.write_text("x", encoding="utf-8")
        bad_file = client.post("/api/v1/desktop/library/folder", json={"path": str(not_dir)})
        assert bad_file.status_code == 400
        assert bad_file.json()["code"] == "invalid_downloads_dir"

        relative = client.post("/api/v1/desktop/library/folder", json={"path": "relative/path"})
        assert relative.status_code == 400

        custom = tmp_path / "Custom Downloads" / "DOWNLY"
        ok = client.post("/api/v1/desktop/library/folder", json={"path": str(custom)})
        assert ok.status_code == 200, ok.text
        assert ok.json()["downloads_dir"] == str(custom.resolve())
        assert ok.json()["selected"] is True
        assert custom.is_dir()

        again = client.post("/api/v1/desktop/library/folder", json={"path": str(custom)})
        assert again.status_code == 200, again.text
        assert again.json()["changed"] is False


def test_library_delete_rejects_unknown_entry(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        res = client.delete("/api/v1/desktop/library/does-not-exist")
        assert res.status_code == 404
        assert res.json()["code"] == "library_entry_not_found"


def test_desktop_library_never_persists_source_urls(tmp_path: Path, monkeypatch) -> None:
    install_fake_downloader(monkeypatch)
    with make_client(tmp_path) as client:
        job_id, _ = create_completed_job(client)
        client.post(f"/api/v1/media/engine/jobs/{job_id}/save", json={"title": "No URL", "platform": "youtube"})
        index_text = (tmp_path / "data" / "library.json").read_text(encoding="utf-8")
        assert "youtube.com" not in index_text
        assert "abc123" not in index_text
