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


# --- Validation gate: a file VLC cannot open must never be delivered ---

import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_VENDOR_BIN = _REPO_ROOT / "vendor" / "bin"
FFMPEG = str(_VENDOR_BIN / ("ffmpeg.exe" if _VENDOR_BIN.joinpath("ffmpeg.exe").exists() else "ffmpeg"))
FFPROBE = str(_VENDOR_BIN / ("ffprobe.exe" if _VENDOR_BIN.joinpath("ffprobe.exe").exists() else "ffprobe"))
if not Path(FFMPEG).is_file():
    import shutil as _shutil

    FFMPEG = _shutil.which("ffmpeg") or ""
if not Path(FFPROBE).is_file():
    import shutil as _shutil

    FFPROBE = _shutil.which("ffprobe") or ""
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg not available")
needs_ffprobe = pytest.mark.skipif(not FFPROBE, reason="ffprobe not available")


def _make_media(path: Path, video_codec: str, audio_codec: str, *extra: str) -> Path:
    subprocess.run(
        [
            FFMPEG, "-y", "-v", "error",
            "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=10",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", video_codec, "-c:a", audio_codec, *extra, "-shortest", str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path


def test_resolve_ffprobe_prefers_sibling_of_configured_ffmpeg(tmp_path: Path) -> None:
    fake_dir = tmp_path / "bin"
    fake_dir.mkdir()
    fake_ffmpeg = fake_dir / ("ffmpeg.exe" if _VENDOR_BIN.joinpath("ffmpeg.exe").exists() else "ffmpeg")
    fake_ffprobe = fake_dir / ("ffprobe.exe" if _VENDOR_BIN.joinpath("ffmpeg.exe").exists() else "ffprobe")
    fake_ffmpeg.write_bytes(b"x")
    fake_ffprobe.write_bytes(b"x")
    settings = Settings(app_env="test", ffmpeg_location=str(fake_ffmpeg))
    resolved = ytdlp_engine.resolve_ffprobe_path(settings)
    assert resolved == str(fake_ffprobe)


@needs_ffmpeg
@needs_ffprobe
def test_validate_h264_mp4_gets_faststart(tmp_path: Path) -> None:
    source = _make_media(tmp_path / "media.mp4", "libx264", "aac")
    result = ytdlp_engine._validate_and_finalize(FFMPEG, source, "mp4", FFPROBE)
    assert result.suffix == ".mp4"
    data = result.read_bytes()
    # moov atom must come before mdat (faststart) for reliable playback.
    assert data.index(b"moov") < data.index(b"mdat")
    probe = ytdlp_engine._probe_media(FFPROBE, result)
    assert probe["video"] == "h264" and probe["audio"] == "aac"
    assert probe["pix_fmt"] == "yuv420p"
    assert probe["duration"] and probe["duration"] > 0
    assert ytdlp_engine._probe_media(FFMPEG, result)["video"] == "h264"


@needs_ffmpeg
@needs_ffprobe
def test_validate_vp9_opus_webm_transcoded_to_mp4(tmp_path: Path) -> None:
    source = _make_media(tmp_path / "media.webm", "libvpx-vp9", "libopus")
    result = ytdlp_engine._validate_and_finalize(FFMPEG, source, "mp4", FFPROBE)
    assert result.suffix == ".mp4"
    assert result.is_file() and result.stat().st_size > 0
    assert not source.exists()
    probe = ytdlp_engine._probe_media(FFPROBE, result)
    assert ytdlp_engine._container_is_mp4(probe)
    assert probe["video"] == "h264"
    assert probe["pix_fmt"] == "yuv420p"
    assert probe["audio"] == "aac"


@needs_ffmpeg
@needs_ffprobe
def test_validate_mp4_h264_with_mp3_audio_remuxes_audio_to_aac(tmp_path: Path) -> None:
    source = _make_media(tmp_path / "media.mp4", "libx264", "libmp3lame")
    result = ytdlp_engine._validate_and_finalize(FFMPEG, source, "mp4", FFPROBE)
    assert result.suffix == ".mp4"
    probe = ytdlp_engine._probe_media(FFPROBE, result)
    assert probe["video"] == "h264"
    assert probe["pix_fmt"] == "yuv420p"
    assert probe["audio"] == "aac"


@needs_ffmpeg
@needs_ffprobe
def test_validate_mp3_audio_converted_and_validated(tmp_path: Path) -> None:
    source = _make_media(tmp_path / "media.mp4", "libx264", "aac")
    # Audio-only delivery must end as a real MP3.
    result = ytdlp_engine._validate_and_finalize(FFMPEG, source, "mp3", FFPROBE)
    assert result.suffix == ".mp3"
    probe = ytdlp_engine._probe_media(FFPROBE, result)
    assert probe["audio"] == "mp3"
    assert "mp3" in str(probe["format_name"])
    assert not source.exists()


@needs_ffmpeg
@needs_ffprobe
def test_validate_corrupt_file_rejected(tmp_path: Path) -> None:
    broken = tmp_path / "media.mp4"
    broken.write_bytes(b"this is not a video file at all" * 100)
    with pytest.raises(ytdlp_engine._InvalidMediaError):
        ytdlp_engine._validate_and_finalize(FFMPEG, broken, "mp4", FFPROBE)


@needs_ffmpeg
@needs_ffprobe
def test_validate_truncated_mp4_rejected(tmp_path: Path) -> None:
    source = _make_media(tmp_path / "media.mp4", "libx264", "aac")
    data = source.read_bytes()
    source.write_bytes(data[: len(data) // 3])  # header ok, body cut off
    with pytest.raises(ytdlp_engine._InvalidMediaError):
        ytdlp_engine._validate_and_finalize(FFMPEG, source, "mp4", FFPROBE)


@needs_ffmpeg
@needs_ffprobe
def test_validate_failed_conversion_keeps_source(tmp_path: Path, monkeypatch) -> None:
    source = _make_media(tmp_path / "media.webm", "libvpx-vp9", "libopus")
    original_size = source.stat().st_size
    monkeypatch.setattr(ytdlp_engine, "_encode_media", lambda *a, **k: False)
    with pytest.raises(ytdlp_engine._InvalidMediaError):
        ytdlp_engine._validate_and_finalize(FFMPEG, source, "mp4", FFPROBE)
    assert source.is_file() and source.stat().st_size == original_size
    assert not list(tmp_path.glob("*.compat.mp4"))


def test_validate_without_ffmpeg_rejects_non_mp4(tmp_path: Path) -> None:
    broken = tmp_path / "media.mp4"
    broken.write_bytes(b"<html>error page</html>" * 50)
    with pytest.raises(ytdlp_engine._InvalidMediaError):
        ytdlp_engine._validate_and_finalize(None, broken, "mp4")
