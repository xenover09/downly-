from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.desktop import build_desktop_settings, create_desktop_app, pick_free_port

SECRET = "desktop-test-signing-secret-1234567890"
BASE_URL = "http://127.0.0.1:8123"


def make_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "frontend_dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root>DOWNLY</div>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('downly');", encoding="utf-8")
    return dist


def make_settings(**overrides) -> Settings:
    values = dict(
        app_env="production",
        downly_signing_secret=SECRET,
        cors_origins=f"{BASE_URL},http://localhost:8123",
        rate_limit_requests=1000,
    )
    values.update(overrides)
    return Settings(**values)


def make_client(tmp_path: Path, **setting_overrides) -> TestClient:
    app = create_desktop_app(make_settings(**setting_overrides), make_dist(tmp_path))
    return TestClient(app, base_url=BASE_URL)


def test_desktop_serves_spa_and_api_from_same_origin(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        index = client.get("/")
        assert index.status_code == 200
        assert "DOWNLY" in index.text
        assert "default-src 'self'" in index.headers["content-security-policy"]
        assert index.headers["cache-control"] == "no-store"
        assert index.headers["x-frame-options"] == "DENY"
        assert index.headers["x-content-type-options"] == "nosniff"

        faq = client.get("/faq")
        assert faq.status_code == 200
        assert "DOWNLY" in faq.text

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text
        assert "immutable" in asset.headers["cache-control"]

        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"


def test_desktop_does_not_serve_spa_for_unknown_api_or_assets(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        missing_api = client.get("/api/v1/not-a-real-route")
        assert missing_api.status_code == 404
        assert "<div id=root>" not in missing_api.text

        missing_asset = client.get("/assets/missing.js")
        assert missing_asset.status_code == 404
        assert "<div id=root>" not in missing_asset.text


def test_desktop_rejects_untrusted_host_headers(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        ok = client.get("/", headers={"host": "127.0.0.1:8123"})
        assert ok.status_code == 200

        rebound = client.get("/", headers={"host": "evil.example:8123"})
        assert rebound.status_code == 400

        api_rebound = client.get("/api/v1/health", headers={"host": "evil.example"})
        assert api_rebound.status_code == 400

        engine_disabled = client.post(
            "/api/v1/media/engine/inspect",
            json={"url": "https://youtu.be/dQw4w9WgXcQ"},
        )
        assert engine_disabled.status_code == 404


def test_desktop_settings_are_locked_down_and_random(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    ffmpeg = bin_dir / "ffmpeg.exe"
    ffmpeg.write_bytes(b"fake")

    first = build_desktop_settings(8765, bin_dir)
    second = build_desktop_settings(8765, bin_dir)

    assert first.app_env == "production"
    assert first.cors_origins == "http://127.0.0.1:8765,http://localhost:8765"
    assert first.trust_proxy_headers is False
    assert first.ffmpeg_location == str(ffmpeg)
    assert len(first.downly_signing_secret) == 64
    assert first.downly_signing_secret != second.downly_signing_secret
    assert first.enable_engine_api is True
    assert first.engine_api_enabled is True
    assert Settings(app_env="production", downly_signing_secret=SECRET).engine_api_enabled is False
    assert Settings(app_env="development").engine_api_enabled is True


def test_desktop_port_and_frontend_layouts(tmp_path: Path, monkeypatch) -> None:
    from app import desktop

    port = pick_free_port()
    assert 1024 <= port <= 65535

    monkeypatch.setattr(desktop, "bundle_root", lambda: tmp_path)
    assert desktop.frontend_dir() == tmp_path / "frontend" / "dist"

    bundled = tmp_path / "frontend_dist"
    bundled.mkdir()
    assert desktop.frontend_dir() == bundled


def test_parse_args_window_flags() -> None:
    from app.desktop import parse_args

    assert parse_args([]).no_window is False
    assert parse_args(["--no-window"]).no_window is True
    assert parse_args(["--self-test"]).self_test is True


def test_webview2_check_is_permissive_off_windows(monkeypatch) -> None:
    from app import desktop

    monkeypatch.setattr(desktop.os, "name", "posix")
    assert desktop.is_webview2_installed() is True


def test_app_window_show_without_window_returns_false() -> None:
    from app.desktop import AppWindow

    assert AppWindow().show() is False
