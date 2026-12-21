from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services import ytdlp_engine
from app.api import routes


def make_client() -> TestClient:
    settings = Settings(
        app_env="test",
        downly_signing_secret="test-signing-secret-1234567890",
        cors_origins="http://localhost:5173",
        rate_limit_requests=30,
        max_download_size_mb=5,
    )
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    async_client = httpx.AsyncClient(transport=transport, follow_redirects=False)
    return TestClient(create_app(settings=settings, http_client=async_client, verify_dns=False))


def test_engine_inspect_returns_real_format_choices(monkeypatch) -> None:
    monkeypatch.setattr(ytdlp_engine, "_extract_info", lambda url, settings: {
        "id": "abc123",
        "title": "Public test video",
        "webpage_url": url,
        "extractor_key": "Youtube",
        "duration": 65,
        "thumbnail": "https://i.ytimg.com/vi/abc123/hqdefault.jpg",
        "uploader": "Test channel",
        "formats": [
            {"format_id": "18", "height": 360, "vcodec": "avc1", "acodec": "mp4a"},
            {"format_id": "137", "height": 1080, "vcodec": "avc1", "acodec": "none"},
            {"format_id": "140", "height": None, "vcodec": "none", "acodec": "mp4a"},
        ],
    })
    with make_client() as client:
        response = client.post("/api/v1/media/engine/inspect", json={"url": "https://www.youtube.com/watch?v=abc123"})
    assert response.status_code == 200
    body = response.json()
    assert body["download_capability"] == "available"
    assert body["metadata_source"].startswith("yt-dlp")
    assert any(item["id"] == "audio_mp3" and item["download_token"] for item in body["formats"])
    assert any(item["id"] == "height_1080" and item["downloadable"] for item in body["formats"])
    assert body["thumbnail_download_token"]


def test_engine_download_streams_extracted_file(monkeypatch, tmp_path) -> None:
    media_file = tmp_path / "fixture.mp4"
    media_file.write_bytes(b"fake-video-content")
    monkeypatch.setattr(routes, "download_with_ytdlp", lambda token, settings: (str(media_file), "fixture.mp4", "video/mp4"))
    with make_client() as client:
        response = client.get("/api/v1/media/engine/download?token=mock-signed-token-long-enough")
    assert response.status_code == 200
    assert response.content == b"fake-video-content"
    assert response.headers["content-type"].startswith("video/mp4")


def test_engine_inspect_offers_public_image_download(monkeypatch) -> None:
    monkeypatch.setattr(ytdlp_engine, "_extract_info", lambda url, settings: {
        "id": "pin123",
        "title": "Public pin image",
        "webpage_url": url,
        "extractor_key": "Pinterest",
        "ext": "jpg",
        "url": "https://i.pinimg.com/originals/example.jpg",
        "formats": [],
    })
    settings = Settings(downly_signing_secret="test-signing-secret-1234567890")
    result = ytdlp_engine.inspect_with_ytdlp("https://www.pinterest.com/pin/123456/", settings)
    image_format = next(item for item in result.formats if item.id == "image_original")
    assert result.media_type == "image"
    assert image_format.format == "jpg"
    payload = ytdlp_engine._verify_payload(image_format.download_token or "", settings.downly_signing_secret)
    assert payload["selector"] == "best"
    assert payload["ext"] == "jpg"


def test_download_engine_uses_signed_format_selector(monkeypatch) -> None:
    # Fake download bytes are not a real MP4; validation is covered separately.
    monkeypatch.setattr(ytdlp_engine, "_validate_and_finalize", lambda ffmpeg, path, ext: path)
    from pathlib import Path
    import tempfile
    import time

    settings = Settings(downly_signing_secret="test-signing-secret-1234567890", max_download_size_mb=5)
    temp_root = Path(tempfile.mkdtemp(prefix="downly_test_"))

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def download(self, urls):
            output = Path(self.options["outtmpl"].replace("%(ext)s", "mp4"))
            output.write_bytes(b"real-engine-test-output")

    monkeypatch.setattr(ytdlp_engine, "_youtube_dl_class", lambda: FakeYoutubeDL)
    token = ytdlp_engine._sign_payload({
        "url": "https://www.youtube.com/watch?v=abc123",
        "platform": "youtube",
        "selector": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/bestvideo*+bestaudio/best",
        "ext": "mp4",
        "title": "Fixture video",
        "exp": int(time.time()) + 60,
    }, settings.downly_signing_secret)
    file_path, filename, mime = ytdlp_engine.download_with_ytdlp(token, settings)
    assert Path(file_path).read_bytes() == b"real-engine-test-output"
    assert filename == "Fixture_video.mp4"
    assert mime == "video/mp4"
    import shutil
    shutil.rmtree(Path(file_path).parent, ignore_errors=True)


def test_engine_inspect_handles_tiktok_extractor(monkeypatch) -> None:
    from app.schemas.media import PlatformName

    monkeypatch.setattr(ytdlp_engine, "_extract_info", lambda url, settings: {
        "id": "7312345678901234567",
        "title": "Public TikTok clip",
        "webpage_url": "https://www.tiktok.com/@creator/video/7312345678901234567",
        "extractor_key": "TikTok",
        "thumbnail": "https://p16-sign-va.tiktokcdn.com/tos-maliva-p-0068/thumb.jpeg",
        "uploader": "Creator Studio",
        "formats": [
            {"format_id": "download", "height": 720, "vcodec": "h264", "acodec": "aac"},
        ],
    })
    with make_client() as client:
        response = client.post(
            "/api/v1/media/engine/inspect",
            json={"url": "https://www.tiktok.com/@creator/video/7312345678901234567"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["platform"] == "tiktok"
    assert body["platform_display_name"] == "TikTok"
    assert body["download_capability"] == "available"
    assert body["creator_name"] == "Creator Studio"
    assert body["thumbnail_download_token"]
    assert any(item["id"] == "best" and item["download_token"] for item in body["formats"])
    assert ytdlp_engine._platform_from_payload({"extractor_key": "TikTok"}) == PlatformName.TIKTOK
