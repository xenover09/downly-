"""Regression tests for the pure-black frameless window bug.

The window used to navigate straight to the app URL on a near-black
background: any WebView2 paint/navigation failure (or a stale
runtime.json pointing at a dead server) left a huge black window with
no controls. Now: splash-first window, JS heartbeat watchdog, frontend
verification before navigation, stale-instance check.
"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app import desktop
from app.core.config import Settings
from app.desktop import (
    WindowApi,
    create_desktop_app,
    splash_html,
    verify_frontend,
)

SECRET = "test-secret-for-downly-desktop-tests-0123456789"
BASE_URL = "http://127.0.0.1:8123"


def make_dist(tmp_path: Path, *, with_assets: bool = True) -> Path:
    dist = tmp_path / "frontend_dist"
    (dist / "assets").mkdir(parents=True)
    asset_tags = (
        '<script type="module" src="/assets/app.js"></script>'
        '<link rel="stylesheet" href="/assets/app.css">'
        if with_assets
        else ""
    )
    (dist / "index.html").write_text(
        f'<!doctype html><div id="root">DOWNLY</div>{asset_tags}', encoding="utf-8"
    )
    if with_assets:
        (dist / "assets" / "app.js").write_text("console.log('downly');", encoding="utf-8")
        (dist / "assets" / "app.css").write_text("body{}", encoding="utf-8")
    return dist


def make_settings() -> Settings:
    return Settings(
        app_env="production",
        downly_signing_secret=SECRET,
        cors_origins=f"{BASE_URL},http://localhost:8123",
        rate_limit_requests=1000,
    )


class _FakeResponse:
    def __init__(self, status_code: int, text: str = "", content: bytes = b"x"):
        self.status_code = status_code
        self.text = text
        self.content = content


def _patch_httpx(monkeypatch, handler) -> None:
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get(self, url):
            return handler(url)

    monkeypatch.setattr(desktop.httpx, "Client", FakeClient)


def test_verify_frontend_ok_when_shell_and_assets_served(monkeypatch) -> None:
    def handler(url: str):
        if url.endswith("/"):
            return _FakeResponse(
                200,
                '<div id="root"></div><script src="/assets/app.js"></script>'
                '<link href="/assets/app.css">',
            )
        return _FakeResponse(200, "asset")

    _patch_httpx(monkeypatch, handler)
    ok, detail = verify_frontend(BASE_URL)
    assert ok, detail


def test_verify_frontend_fails_on_dead_server(monkeypatch) -> None:
    def handler(url: str):
        raise desktop.httpx.ConnectError("refused")

    _patch_httpx(monkeypatch, handler)
    ok, detail = verify_frontend(BASE_URL)
    assert not ok
    assert "unreachable" in detail


def test_verify_frontend_fails_on_missing_asset(monkeypatch) -> None:
    def handler(url: str):
        if url.endswith("/"):
            return _FakeResponse(200, '<div id="root"></div><script src="/assets/gone.js"></script>')
        return _FakeResponse(404, "", b"")

    _patch_httpx(monkeypatch, handler)
    ok, detail = verify_frontend(BASE_URL)
    assert not ok
    assert "gone.js" in detail


def test_splash_is_visible_closable_and_reports_heartbeat(tmp_path: Path) -> None:
    html = splash_html(tmp_path / "downly.log")
    assert "DOWN" in html and "Starting Downly" in html
    assert "ui_ready('splash')" in html
    assert "pywebview-drag-region" in html
    assert 'id="close"' in html
    assert "__downlyError" in html
    assert "downly.log" in html


def test_window_api_heartbeat_events() -> None:
    api = WindowApi(url=BASE_URL)
    assert not api.splash_ready.is_set() and not api.app_ready.is_set()
    api.ui_ready("splash")
    assert api.splash_ready.is_set() and not api.app_ready.is_set()
    api.ui_ready("app")
    assert api.app_ready.is_set()


def test_desktop_app_serves_shell_with_assets(tmp_path: Path) -> None:
    app = create_desktop_app(make_settings(), make_dist(tmp_path))
    with TestClient(app, base_url=BASE_URL) as client:
        index = client.get("/")
        assert index.status_code == 200
        assert 'id="root"' in index.text
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/assets/app.css").status_code == 200


def test_self_test_flags_missing_frontend_assets(tmp_path: Path) -> None:
    dist = make_dist(tmp_path, with_assets=False)
    problems = desktop.run_self_test_checks(
        make_settings(), dist, tmp_path / "downly.log"
    )
    assert any("assets missing" in p for p in problems)


def test_window_is_frameless_with_light_background() -> None:
    """v1.4.0: frameless custom window restored, light bg anti-black."""
    import inspect

    src = inspect.getsource(desktop.run_app_window)
    assert "frameless=True" in src
    assert "frameless=False" not in src
    assert 'background_color="#F6F7FB"' in src
    assert "#0B0D12" not in src


def test_watchdog_is_time_based_and_fast() -> None:
    import inspect

    src = inspect.getsource(desktop.run_app_window)
    # 10s first check, not the old 35-60s; purely time-based wait on the
    # app heartbeat event (works even if splash JS never runs).
    assert "timeout=10 if attempt == 0 else 20" in src
    assert "timeout=35" not in src


def test_window_api_reports_frameless_mode() -> None:
    assert WindowApi(url=BASE_URL).window_mode() == "frameless"


def test_splash_is_light_not_black(tmp_path: Path) -> None:
    html = splash_html(tmp_path / "downly.log")
    assert "#F6F7FB" in html
    assert "#0B0D12" not in html


def test_build_browser_args_forces_software_rendering():
    from app.desktop import build_browser_args
    args = build_browser_args("")
    assert "--disable-gpu" in args
    assert "--disable-gpu-compositing" in args
    assert "--use-angle=swiftshader" in args
    # existing user flags preserved, no duplicates
    args2 = build_browser_args("--disable-gpu --foo=1")
    assert args2.split().count("--disable-gpu") == 1
    assert "--foo=1" in args2


def test_paint_marker_stale_detection(tmp_path, monkeypatch):
    import app.desktop as d
    monkeypatch.setattr(d, "data_dir", lambda: tmp_path)
    assert d.check_and_set_paint_marker() is False  # first launch
    assert d.check_and_set_paint_marker() is True   # never cleared = stale
    d.clear_paint_marker()
    assert d.check_and_set_paint_marker() is False
