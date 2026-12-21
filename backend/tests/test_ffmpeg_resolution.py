from __future__ import annotations

import shutil
import time
from pathlib import Path

from app.core.config import Settings
from app.services import ytdlp_engine

SECRET = "ffmpeg-test-signing-secret-1234567890"


def _make_settings(**overrides) -> Settings:
    defaults = dict(downly_signing_secret=SECRET, max_download_size_mb=5)
    defaults.update(overrides)
    return Settings(**defaults)


def test_resolve_ffmpeg_location_env_directory_and_explicit_path(tmp_path: Path, monkeypatch) -> None:
    for name in ("FFMPEG_PATH", "FFMPEG_LOCATION", "FFMPEG_BINARY", "DOWNLY_BIN_DIR"):
        monkeypatch.delenv(name, raising=False)
    fake_bin = tmp_path / "ffmpeg-dir"
    fake_bin.mkdir()
    fake_ffmpeg = fake_bin / ("ffmpeg.exe" if __import__("os").name == "nt" else "ffmpeg")
    fake_ffmpeg.write_bytes(b"fake")
    monkeypatch.setenv("FFMPEG_LOCATION", str(fake_bin))

    assert ytdlp_engine.resolve_ffmpeg_path(_make_settings()) == str(fake_ffmpeg)


def test_resolve_ffmpeg_finds_repo_vendor_binary_without_env(monkeypatch) -> None:
    for name in ("FFMPEG_PATH", "FFMPEG_LOCATION", "FFMPEG_BINARY", "DOWNLY_BIN_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setenv("PATH", "")

    resolved = ytdlp_engine.resolve_ffmpeg_path(_make_settings(ffmpeg_location=""))

    vendor_ffmpeg = Path(__file__).resolve().parents[2] / "vendor" / "bin" / "ffmpeg.exe"
    if vendor_ffmpeg.is_file():
        assert resolved is not None
        assert Path(resolved).resolve() == vendor_ffmpeg.resolve()


def _sample_info(url: str) -> dict:
    return {
        "id": "abc123",
        "title": "Fallback Fixture Video",
        "webpage_url": url,
        "extractor_key": "Youtube",
        "duration": 42,
        "uploader": "Fixture Channel",
        "thumbnail": "https://i.ytimg.com/vi/abc123/hqdefault.jpg",
        "formats": [
            {"format_id": "18", "height": 360, "vcodec": "avc1", "acodec": "mp4a"},
            {"format_id": "137", "height": 1080, "vcodec": "avc1", "acodec": "none"},
            {"format_id": "140", "height": None, "vcodec": "none", "acodec": "mp4a"},
        ],
    }


def test_inspect_without_ffmpeg_uses_single_file_selectors_and_disables_mp3(monkeypatch) -> None:
    ytdlp_engine._inspect_cache.clear()
    monkeypatch.setattr(
        ytdlp_engine,
        "_extract_info",
        lambda url, settings: _sample_info("https://www.youtube.com/watch?v=fallback001"),
    )
    monkeypatch.setattr(ytdlp_engine, "resolve_ffmpeg_path", lambda settings: None)

    result = ytdlp_engine.inspect_with_ytdlp(
        "https://www.youtube.com/watch?v=fallback001", _make_settings()
    )

    mp3 = next(item for item in result.formats if item.id == "audio_mp3")
    assert mp3.downloadable is False
    assert "Requires FFmpeg" in (mp3.source_note or "")
    assert result.limitation_reason and "single-file formats" in result.limitation_reason

    video_formats = [item for item in result.formats if item.id != "audio_mp3"]
    assert video_formats
    for item in video_formats:
        assert item.downloadable is True
        payload = ytdlp_engine._verify_payload(item.download_token or "", SECRET)
        assert "+" not in payload["selector"]
        ytdlp_engine.validate_download_payload(payload)
        if item.id == "best":
            assert payload["selector"] == ytdlp_engine.PROGRESSIVE_BEST_SELECTOR
        else:
            assert payload["selector"].startswith("best[height<=")
        assert "FFmpeg not found" in (item.source_note or "")


def test_inspect_with_ffmpeg_keeps_merge_selectors_and_mp3(monkeypatch) -> None:
    ytdlp_engine._inspect_cache.clear()
    monkeypatch.setattr(
        ytdlp_engine,
        "_extract_info",
        lambda url, settings: _sample_info("https://www.youtube.com/watch?v=merged002"),
    )
    monkeypatch.setattr(ytdlp_engine, "resolve_ffmpeg_path", lambda settings: "C:/ffmpeg/bin/ffmpeg.exe")

    result = ytdlp_engine.inspect_with_ytdlp(
        "https://www.youtube.com/watch?v=merged002", _make_settings()
    )

    mp3 = next(item for item in result.formats if item.id == "audio_mp3")
    assert mp3.downloadable is True
    best = next(item for item in result.formats if item.id == "best")
    payload = ytdlp_engine._verify_payload(best.download_token or "", SECRET)
    assert payload["selector"] == ytdlp_engine.BEST_SELECTOR
    assert result.limitation_reason is None


def test_inspect_caps_best_at_full_hd_and_hides_oversized_qualities(monkeypatch) -> None:
    ytdlp_engine._inspect_cache.clear()
    info = {
        "id": "cap001",
        "title": "Capped Fixture Video",
        "webpage_url": "https://www.youtube.com/watch?v=cap001",
        "extractor_key": "Youtube",
        "duration": 213,
        "formats": [
            {"format_id": "313", "height": 2160, "width": 3840, "ext": "webm", "vcodec": "vp9", "acodec": "none", "filesize": 350_000_000},
            {"format_id": "271", "height": 1440, "width": 2560, "ext": "webm", "vcodec": "vp9", "acodec": "none", "filesize": 150_000_000},
            {"format_id": "137", "height": 1080, "width": 1920, "ext": "mp4", "vcodec": "avc1", "acodec": "none", "filesize": 80_000_000},
            {"format_id": "136", "height": 720, "width": 1280, "ext": "mp4", "vcodec": "avc1", "acodec": "none", "filesize": 20_000_000},
            {"format_id": "140", "height": None, "ext": "m4a", "vcodec": "none", "acodec": "mp4a", "filesize": 3_000_000},
        ],
    }
    monkeypatch.setattr(ytdlp_engine, "_extract_info", lambda url, settings: info)
    monkeypatch.setattr(ytdlp_engine, "resolve_ffmpeg_path", lambda settings: "C:/ffmpeg/bin/ffmpeg.exe")

    result = ytdlp_engine.inspect_with_ytdlp(
        "https://www.youtube.com/watch?v=cap001", _make_settings(max_download_size_mb=200)
    )

    by_id = {item.id: item for item in result.formats}
    # "best" is capped at Full HD, so its estimate comes from the 1080p mp4 + audio.
    best = by_id["best"]
    assert best.file_size_bytes == 83_000_000
    assert "width<=1920" in ytdlp_engine.BEST_SELECTOR
    assert "height<=1920" in ytdlp_engine.BEST_SELECTOR
    assert ytdlp_engine._verify_payload(best.download_token or "", SECRET)["selector"] == ytdlp_engine.BEST_SELECTOR
    # 4K exceeds the 200 MB limit and is hidden; 1440p/1080p/720p fit and stay selectable.
    assert "height_2160" not in by_id
    assert {"height_1440", "height_1080", "height_720"} <= set(by_id)
    assert by_id["height_1080"].file_size_bytes == 83_000_000
    payload_1080 = ytdlp_engine._verify_payload(by_id["height_1080"].download_token or "", SECRET)
    assert payload_1080["selector"].startswith("bestvideo[height<=1080]")


def test_download_without_ffmpeg_rewrites_merge_selector_to_single_file(monkeypatch) -> None:
    captured: dict = {}

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def download(self, urls):
            captured["format"] = self.options["format"]
            output = Path(self.options["outtmpl"].replace("%(ext)s", "mp4"))
            output.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"single-file-bytes")

    monkeypatch.setattr(ytdlp_engine, "_youtube_dl_class", lambda: FakeYoutubeDL)
    monkeypatch.setattr(ytdlp_engine, "resolve_ffmpeg_path", lambda settings: None)
    monkeypatch.setattr(ytdlp_engine, "_get_cached_info", lambda cache_id: None)

    payload = {
        "url": "https://www.youtube.com/watch?v=abc123",
        "platform": "youtube",
        "selector": ytdlp_engine.BEST_SELECTOR,
        "ext": "mp4",
        "title": "No FFmpeg Clip",
        "exp": int(time.time()) + 60,
    }
    file_path, filename, mime = ytdlp_engine._perform_download(payload, _make_settings())
    try:
        assert captured["format"] == ytdlp_engine.PROGRESSIVE_BEST_SELECTOR
        assert Path(file_path).read_bytes().endswith(b"single-file-bytes")
        assert filename == "No_FFmpeg_Clip.mp4"
        assert mime == "video/mp4"
    finally:
        shutil.rmtree(Path(file_path).parent, ignore_errors=True)
