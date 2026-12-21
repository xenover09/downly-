from __future__ import annotations

import shutil
import time
from pathlib import Path

from app.core.config import Settings
from app.services import ytdlp_engine

SECRET = "test-signing-secret-1234567890"


def test_definitive_unavailable_does_not_block_client_fallback() -> None:
    assert not ytdlp_engine._is_definitive_unavailable("ERROR: [youtube] abc: No video formats found!")
    assert not ytdlp_engine._is_definitive_unavailable("Requested format is not available")
    assert not ytdlp_engine._is_definitive_unavailable("Sign in to confirm you're not a bot")
    assert ytdlp_engine._is_definitive_unavailable(
        "ERROR: [youtube] abc: Private video. Sign in if you've been granted access to this video"
    )
    assert ytdlp_engine._is_definitive_unavailable("Video unavailable")


def test_extract_info_prefers_fast_youtube_client(monkeypatch) -> None:
    calls = []

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options
            calls.append(options)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            return {"formats": [{"format_id": "18"}]}

    monkeypatch.setattr(ytdlp_engine, "_youtube_dl_class", lambda: FakeYoutubeDL)
    settings = Settings(downly_signing_secret=SECRET)

    info = ytdlp_engine._extract_info("https://www.youtube.com/watch?v=abc123", settings)

    assert info["formats"][0]["format_id"] == "18"
    assert len(calls) == 1
    assert calls[0]["extractor_args"] == {"youtube": {"player_client": ["visionos"]}}


def test_extract_info_falls_back_to_default_youtube_clients(monkeypatch) -> None:
    calls = []

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options
            calls.append(options)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            if "extractor_args" in self.options:
                raise RuntimeError("No video formats found!")
            return {"formats": [{"format_id": "18"}]}

    monkeypatch.setattr(ytdlp_engine, "_youtube_dl_class", lambda: FakeYoutubeDL)
    settings = Settings(downly_signing_secret=SECRET)

    info = ytdlp_engine._extract_info("https://www.youtube.com/watch?v=abc123", settings)

    assert info["formats"][0]["format_id"] == "18"
    assert len(calls) == 2
    assert calls[0]["extractor_args"] == {"youtube": {"player_client": ["visionos"]}}
    assert "extractor_args" not in calls[1]


def test_extract_info_skips_fast_client_for_non_youtube(monkeypatch) -> None:
    calls = []

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options
            calls.append(options)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            return {"formats": [{"format_id": "image"}]}

    monkeypatch.setattr(ytdlp_engine, "_youtube_dl_class", lambda: FakeYoutubeDL)
    settings = Settings(downly_signing_secret=SECRET)

    ytdlp_engine._extract_info("https://www.pinterest.com/pin/123456/", settings)

    assert len(calls) == 1
    assert "extractor_args" not in calls[0]


def test_info_cache_round_trip_and_prepare_strips_processed_fields() -> None:
    ytdlp_engine._info_cache.clear()
    try:
        settings = Settings(downly_signing_secret=SECRET, app_env="development", info_cache_ttl_seconds=60)
        info = {
            "id": "abc123",
            "title": "Cached Video",
            "webpage_url": "https://www.youtube.com/watch?v=abc123",
            "formats": [
                {"format_id": "140", "ext": "m4a", "url": "https://example.invalid/audio"},
                {"format_id": "251", "ext": "webm", "url": "https://example.invalid/audio2"},
            ],
            # Top-level fields copied from the initially selected format:
            "url": "https://example.invalid/stale-video",
            "format_id": "137+140",
            "protocol": "https",
            "requested_formats": [{"format_id": "137", "url": "https://example.invalid/stale"}],
            "requested_downloads": [],
            "requested_subtitles": None,
            "_format_sort_fields": ["hasvid"],
        }

        cache_id = ytdlp_engine._store_info(info, settings)
        assert cache_id
        loaded = ytdlp_engine._get_cached_info(cache_id)
        assert loaded is not None
        assert loaded["title"] == "Cached Video"
        assert ytdlp_engine._get_cached_info("missing-cache-id") is None

        cleaned = ytdlp_engine._prepare_cached_info(loaded)
        for stale_key in ("url", "format_id", "protocol", "requested_formats", "requested_downloads", "_format_sort_fields"):
            assert stale_key not in cleaned
        assert cleaned["title"] == "Cached Video"
        assert [fmt["format_id"] for fmt in cleaned["formats"]] == ["140", "251"]
        # Preparing must not mutate the cached entry.
        assert "requested_formats" in loaded
    finally:
        ytdlp_engine._info_cache.clear()


def test_cached_info_download_skips_reextraction(monkeypatch) -> None:
    settings = Settings(downly_signing_secret=SECRET, max_download_size_mb=5)
    cached = {
        "id": "abc123",
        "title": "Cached Video",
        "webpage_url": "https://www.youtube.com/watch?v=abc123",
        "extractor_key": "Youtube",
        "formats": [{"format_id": "140", "ext": "m4a", "url": "https://example.invalid/audio"}],
        "url": "https://example.invalid/stale-video",
        "requested_formats": [{"format_id": "137", "url": "https://example.invalid/stale"}],
        "requested_downloads": [],
        "requested_subtitles": None,
        "format_id": "137+140",
        "protocol": "https",
    }
    captured: dict = {}

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def process_ie_result(self, info, download=False):
            captured["info"] = info
            captured["download"] = download
            output = Path(self.options["outtmpl"].replace("%(ext)s", "mp3"))
            output.write_bytes(b"cached-mp3-bytes")

        def download(self, urls):
            raise AssertionError("fresh extraction must not run when cached info succeeds")

    monkeypatch.setattr(ytdlp_engine, "_youtube_dl_class", lambda: FakeYoutubeDL)
    monkeypatch.setattr(
        ytdlp_engine, "_get_cached_info", lambda cache_id: cached if cache_id == "cache-123" else None
    )
    monkeypatch.setattr(ytdlp_engine, "resolve_ffmpeg_path", lambda settings: "C:/ffmpeg/bin/ffmpeg.exe")

    payload = {
        "url": "https://www.youtube.com/watch?v=abc123",
        "platform": "youtube",
        "selector": ytdlp_engine.AUDIO_SELECTOR,
        "ext": "mp3",
        "title": "Cached Video",
        "exp": int(time.time()) + 60,
        "cache_id": "cache-123",
        "audio_only": True,
    }
    file_path, filename, mime = ytdlp_engine._perform_download(payload, settings)
    try:
        assert captured["download"] is True
        assert "requested_formats" not in captured["info"]
        assert "requested_downloads" not in captured["info"]
        assert "url" not in captured["info"]
        assert "format_id" not in captured["info"]
        assert captured["info"]["formats"][0]["format_id"] == "140"
        assert captured["info"]["title"] == "Cached Video"
        assert Path(file_path).read_bytes() == b"cached-mp3-bytes"
        assert filename == "Cached_Video.mp3"
        assert mime == "audio/mpeg"
    finally:
        shutil.rmtree(Path(file_path).parent, ignore_errors=True)


def test_cached_info_failure_falls_back_to_fresh_extraction(monkeypatch) -> None:
    settings = Settings(downly_signing_secret=SECRET, max_download_size_mb=5)
    cached = {
        "id": "abc123",
        "title": "Cached Video",
        "webpage_url": "https://www.youtube.com/watch?v=abc123",
        "extractor_key": "Youtube",
        "formats": [{"format_id": "18", "ext": "mp4", "url": "https://example.invalid/expired"}],
    }
    calls = {"processed": 0, "downloaded": 0}

    class FakeYoutubeDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def process_ie_result(self, info, download=False):
            calls["processed"] += 1
            raise RuntimeError("HTTP Error 403: Forbidden")

        def download(self, urls):
            calls["downloaded"] += 1
            output = Path(self.options["outtmpl"].replace("%(ext)s", "mp4"))
            output.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"fresh-video-bytes")

    monkeypatch.setattr(ytdlp_engine, "_youtube_dl_class", lambda: FakeYoutubeDL)
    monkeypatch.setattr(ytdlp_engine, "_get_cached_info", lambda cache_id: cached)
    monkeypatch.setattr(ytdlp_engine, "resolve_ffmpeg_path", lambda settings: "C:/ffmpeg/bin/ffmpeg.exe")

    payload = {
        "url": "https://www.youtube.com/watch?v=abc123",
        "platform": "youtube",
        "selector": ytdlp_engine.BEST_SELECTOR,
        "ext": "mp4",
        "title": "Cached Video",
        "exp": int(time.time()) + 60,
        "cache_id": "cache-123",
    }
    file_path, filename, mime = ytdlp_engine._perform_download(payload, settings)
    try:
        assert calls == {"processed": 1, "downloaded": 1}
        assert Path(file_path).read_bytes().endswith(b"fresh-video-bytes")
        assert filename == "Cached_Video.mp4"
        assert mime == "video/mp4"
    finally:
        shutil.rmtree(Path(file_path).parent, ignore_errors=True)
