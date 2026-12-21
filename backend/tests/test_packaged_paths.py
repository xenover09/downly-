"""Packaged-build regression tests.

The installed app kept failing on user PCs while source tests passed:
bundled ffmpeg/node live in _internal/bin, the version was hardcoded
1.0.0, and without FFmpeg the selector could still pick AV1-in-MP4.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from app.core.config import Settings
from app.services import ytdlp_engine
from app.version import APP_VERSION

SECRET = "packaged-paths-test-secret-0123456789"


def _settings(**overrides) -> Settings:
    defaults = dict(downly_signing_secret=SECRET, ffmpeg_location="")
    defaults.update(overrides)
    return Settings(**defaults)


def _clear_bin_env(monkeypatch) -> None:
    for name in ("FFMPEG_PATH", "FFMPEG_LOCATION", "FFMPEG_BINARY", "DOWNLY_BIN_DIR"):
        monkeypatch.delenv(name, raising=False)


def test_version_is_not_hardcoded_old() -> None:
    assert APP_VERSION != "1.0.0"
    assert _settings().app_version == APP_VERSION


def test_ffmpeg_and_node_found_in_packaged_internal_bin(tmp_path: Path, monkeypatch) -> None:
    """Simulate PyInstaller layout: _internal/bin/{ffmpeg,node}.exe."""
    _clear_bin_env(monkeypatch)
    internal = tmp_path / "_internal"
    bin_dir = internal / "bin"
    bin_dir.mkdir(parents=True)
    suffix = ".exe" if os.name == "nt" else ""
    for name in ("ffmpeg", "node"):
        (bin_dir / f"{name}{suffix}").write_bytes(b"fake")
    monkeypatch.setattr(sys, "_MEIPASS", str(internal), raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / f"DOWNLY{suffix}"))
    monkeypatch.setenv("PATH", "")

    assert ytdlp_engine.resolve_ffmpeg_path(_settings()) == str(bin_dir / f"ffmpeg{suffix}")
    assert ytdlp_engine.resolve_node_path() == str(bin_dir / f"node{suffix}")
    runtimes = ytdlp_engine._js_runtimes()
    assert runtimes == {"node": {"path": str(bin_dir / f"node{suffix}")}}


def test_no_ffmpeg_selectors_guarantee_h264_aac() -> None:
    for selector in (
        ytdlp_engine.PROGRESSIVE_BEST_SELECTOR,
        ytdlp_engine._progressive_video_selector("height_720", 720),
    ):
        assert "vcodec^=avc1" in selector
        assert "acodec^=mp4a" in selector
        # No generic fallback that could select AV1/VP9 in an .mp4.
        assert "/best" not in selector
        assert ytdlp_engine._is_allowed_selector(selector)


def test_remote_solver_not_forced_when_ejs_bundled(monkeypatch) -> None:
    monkeypatch.setattr(ytdlp_engine, "_ejs_installed", lambda: True)
    options = ytdlp_engine._base_options(_settings())
    assert "remote_components" not in options
    monkeypatch.setattr(ytdlp_engine, "_ejs_installed", lambda: False)
    options = ytdlp_engine._base_options(_settings())
    assert options["remote_components"] == {"ejs:github"}


def test_solver_error_is_clear() -> None:
    error = ytdlp_engine._map_extractor_exception(
        Exception("ERROR: [youtube] No supported JavaScript runtime could be found")
    )
    assert error.code == "solver_unavailable"
    assert "reinstall" in (error.detail or "").lower()
