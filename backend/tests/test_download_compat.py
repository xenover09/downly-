from __future__ import annotations

from app.core.config import Settings
from app.services import ytdlp_engine


def test_video_selectors_prefer_h264_aac_for_vlc_compatibility() -> None:
    # An .mp4 extension alone can hold AV1 (YouTube itag 399) which VLC may
    # refuse to play; every video selector must try avc1/mp4a first.
    for selector in (
        ytdlp_engine.BEST_SELECTOR,
        ytdlp_engine._format_selector("height_1080", 1080),
        ytdlp_engine.PROGRESSIVE_BEST_SELECTOR,
        ytdlp_engine._progressive_video_selector("height_720", 720),
    ):
        assert "[vcodec^=avc1]" in selector.split("/")[0]
        assert ytdlp_engine._is_allowed_selector(selector)


def test_base_options_speed_and_reliability() -> None:
    options = ytdlp_engine._base_options(Settings(app_env="test"))
    assert options["concurrent_fragment_downloads"] >= 8
    assert options["http_chunk_size"] >= 10485760
    assert options["retries"] >= 10
    assert options["fragment_retries"] >= 10
    assert options["socket_timeout"] >= 30
    # Cache must stay enabled so the JS solver component is not re-downloaded
    # from GitHub on every extraction.
    assert options.get("cachedir")


def test_desktop_allows_large_downloads() -> None:
    from app.desktop import build_desktop_settings
    from pathlib import Path

    settings = build_desktop_settings(8000, Path("/nonexistent"))
    assert settings.max_download_size_mb >= 2048
