"""Tests for the host's local engine client and runtime discovery."""

from __future__ import annotations

import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from downly_host import engine as engine_module
from downly_host.engine import (
    EngineClient,
    RuntimeHandle,
    _request_json,
    _sanitized_status,
    find_desktop_exe,
    is_valid_desktop_exe,
    launch_desktop,
    ping_runtime,
    read_host_config,
    read_runtime_file,
)
from downly_host.errors import HostError


# --------------------------------------------------------------------- helpers
def write_runtime(tmp_path: Path, payload: object) -> None:
    target = tmp_path / "Downly" / "runtime.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        target.write_text(payload, encoding="utf-8")
    else:
        target.write_text(json.dumps(payload), encoding="utf-8")


def runtime_payload(url: str = "http://127.0.0.1:49952", **overrides):
    data = {"pid": 1234, "port": 49952, "url": url, "started_at": 1767225600, "version": "1.4.1"}
    data.update(overrides)
    return data


class _Server:
    """Tiny local HTTP server for exercising _request_json / ping_runtime."""

    def __init__(self, responder):
        self.responder = responder
        self.requests: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # silence test output
                pass

            def _handle(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                outer.requests.append(
                    {
                        "method": method,
                        "path": self.path,
                        "body": body,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                    }
                )
                status, payload, extra_headers = outer.responder(method, self.path, body)
                self.send_response(status)
                if extra_headers:
                    for key, value in extra_headers.items():
                        self.send_header(key, value)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def do_DELETE(self):
                self._handle("DELETE")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


@pytest.fixture()
def server_factory():
    servers: list[_Server] = []

    def make(responder):
        srv = _Server(responder)
        servers.append(srv)
        return srv

    yield make
    for srv in servers:
        srv.close()


# ----------------------------------------------------------------- _request_json
def test_request_json_success_get_and_post(server_factory):
    def responder(method, path, body):
        if path == "/echo":
            return 200, json.dumps({"method": method, "body": json.loads(body or b"{}")}).encode(), None
        return 200, json.dumps({"status": "ok"}).encode(), None

    srv = server_factory(responder)
    assert _request_json(srv.url + "/api/v1/health", timeout=5) == {"status": "ok"}

    result = _request_json(srv.url + "/echo", method="POST", body={"url": "https://www.youtube.com/watch?v=x"}, timeout=5)
    assert result == {"method": "POST", "body": {"url": "https://www.youtube.com/watch?v=x"}}
    post = srv.requests[-1]
    assert post["headers"]["content-type"] == "application/json"
    assert post["headers"]["accept"] == "application/json"
    assert srv.requests[0]["method"] == "GET"
    assert srv.requests[0]["body"] == b""


def test_request_json_maps_structured_http_errors(server_factory):
    def responder(method, path, body):
        payload = {"code": "media_unavailable", "message": "Private video", "detail": "No bypass", "path": "C:\\secret"}
        return 403, json.dumps(payload).encode(), None

    srv = server_factory(responder)
    with pytest.raises(HostError) as excinfo:
        _request_json(srv.url + "/api/v1/media/engine/inspect", method="POST", body={})
    error = excinfo.value
    assert error.code == "media_unavailable"
    assert error.message == "Private video"
    assert error.detail == "No bypass"
    assert error.http_status == 403
    assert "secret" not in json.dumps(error.to_dict())


def test_request_json_handles_non_json_errors_and_redirects(server_factory):
    def responder(method, path, body):
        if path == "/crash":
            return 500, b"<html>boom</html>", None
        if path == "/redirect":
            return 302, b"", {"Location": "/target"}
        if path == "/target":
            return 200, json.dumps({"secret": True}).encode(), None
        return 200, b"not json", None

    srv = server_factory(responder)
    with pytest.raises(HostError) as excinfo:
        _request_json(srv.url + "/crash", timeout=5)
    assert excinfo.value.code == "backend_error"
    assert excinfo.value.http_status == 500
    assert "boom" not in excinfo.value.message

    with pytest.raises(HostError) as excinfo:
        _request_json(srv.url + "/redirect", timeout=5)
    assert excinfo.value.code == "backend_error"
    assert excinfo.value.http_status == 302
    assert not any(req["path"] == "/target" for req in srv.requests), "redirects must not be followed"

    with pytest.raises(HostError) as excinfo:
        _request_json(srv.url + "/garbage", timeout=5)
    assert excinfo.value.code == "backend_error"


def test_request_json_rejects_oversized_and_malformed_responses(server_factory):
    def responder(method, path, body):
        if path == "/large":
            return 200, json.dumps({"data": "x" * (2 * 1024 * 1024 + 10)}).encode(), None
        return 204, b"", None

    srv = server_factory(responder)
    with pytest.raises(HostError) as excinfo:
        _request_json(srv.url + "/large", timeout=10)
    assert excinfo.value.code == "backend_error"
    assert "oversized" in excinfo.value.message

    with pytest.raises(HostError) as excinfo:
        _request_json(srv.url + "/empty", timeout=5)
    assert excinfo.value.code == "backend_error"


def test_request_json_reports_unreachable_desktop():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    # Windows can take ~2s to report WSAECONNREFUSED on loopback, so use a
    # timeout comfortably above that to exercise the unreachable branch.
    with pytest.raises(HostError) as excinfo:
        _request_json(f"http://127.0.0.1:{port}/api/v1/health", timeout=6)
    assert excinfo.value.code == "desktop_unreachable"


def test_request_json_maps_read_timeout_to_desktop_timeout(server_factory):
    import time as time_module

    def responder(method, path, body):
        time_module.sleep(1.2)
        return 200, json.dumps({"status": "ok"}).encode(), None

    srv = server_factory(responder)
    with pytest.raises(HostError) as excinfo:
        _request_json(srv.url + "/api/v1/health", timeout=0.3)
    error = excinfo.value
    assert error.code == "desktop_timeout"
    assert "too long" in error.message.lower()
    assert error.http_status is None


# --------------------------------------------------------------- runtime.json
@pytest.mark.parametrize(
    "payload",
    [
        runtime_payload(url="https://127.0.0.1:49952"),
        runtime_payload(url="http://localhost:49952"),
        runtime_payload(url="http://127.0.0.2:49952"),
        runtime_payload(url="http://user:pass@127.0.0.1:49952"),
        runtime_payload(url="http://127.0.0.1:49952/api"),
        runtime_payload(url="http://127.0.0.1:49952?x=1"),
        runtime_payload(url="http://127.0.0.1"),
        runtime_payload(url="http://127.0.0.1:0"),
        runtime_payload(url="http://127.0.0.1:99999"),
        runtime_payload(url="http://127.0.0.1:abc"),
        runtime_payload(pid=True),
        runtime_payload(pid=0),
        runtime_payload(pid=-5),
        runtime_payload(pid="1234"),
        runtime_payload(url=123),
        runtime_payload(port=1234),
        "{broken json",
        "[]",
        "",
    ],
)
def test_read_runtime_file_rejects_invalid_payloads(tmp_path, monkeypatch, payload):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    write_runtime(tmp_path, payload)
    assert read_runtime_file() is None


def test_read_runtime_file_accepts_valid_loopback(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert read_runtime_file() is None
    write_runtime(tmp_path, runtime_payload(url="http://127.0.0.1:49952/"))
    info = read_runtime_file()
    assert info == {
        "url": "http://127.0.0.1:49952",
        "pid": 1234,
        "started_at": 1767225600,
        "version": "1.4.1",
    }


def test_ping_runtime_checks_health_and_service_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    write_runtime(tmp_path, runtime_payload(url="http://127.0.0.1:49952"))

    seen = []

    def fake_request(url, **kwargs):
        seen.append(url)
        return {
            "status": "ok",
            "service": "DOWNLY",
            "version": "1.4.1",
            "engine": {"yt_dlp_installed": True},
        }

    monkeypatch.setattr(engine_module, "_request_json", fake_request)
    handle = ping_runtime()
    assert handle is not None
    assert handle.url == "http://127.0.0.1:49952"
    assert handle.version == "1.4.1"
    assert seen == ["http://127.0.0.1:49952/api/v1/health"]

    monkeypatch.setattr(engine_module, "_request_json", lambda *a, **k: {"status": "ok", "service": "OTHER"})
    assert ping_runtime() is None
    monkeypatch.setattr(engine_module, "_request_json", lambda *a, **k: {"status": "degraded", "service": "DOWNLY"})
    assert ping_runtime() is None
    monkeypatch.setattr(engine_module, "_request_json", lambda *a, **k: ["not", "dict"])
    assert ping_runtime() is None

    def boom(*args, **kwargs):
        raise HostError("desktop_unreachable", "down")

    monkeypatch.setattr(engine_module, "_request_json", boom)
    assert ping_runtime() is None


def test_ping_runtime_treats_health_timeout_as_busy_not_stopped(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    write_runtime(tmp_path, runtime_payload(url="http://127.0.0.1:49952", version="1.4.1"))

    def slow_health(*args, **kwargs):
        raise HostError("desktop_timeout", "DOWNLY Desktop took too long to respond.")

    monkeypatch.setattr(engine_module, "_request_json", slow_health)
    monkeypatch.setattr(engine_module, "_runtime_process_alive", lambda pid: True)
    handle = ping_runtime()
    assert handle is not None
    assert handle.url == "http://127.0.0.1:49952"
    assert handle.version == "1.4.1"
    assert handle.health == {}

    # A busy engine must still count as running so callers never auto-launch a
    # second DOWNLY window; engine diagnostics are simply unavailable until the
    # next health check succeeds.
    status = _sanitized_status(handle, True)
    assert status == {"installed": True, "running": True, "version": "1.4.1"}

    # A timeout with a dead PID is a stale runtime.json: Windows can take ~2 s
    # to refuse a closed loopback port, which races with the 2 s health check.
    # In that case the engine must be reported as stopped so auto-start runs.
    monkeypatch.setattr(engine_module, "_runtime_process_alive", lambda pid: False)
    assert ping_runtime() is None

    def refused(*args, **kwargs):
        raise HostError("desktop_unreachable", "Could not reach DOWNLY Desktop on this PC.")

    monkeypatch.setattr(engine_module, "_request_json", refused)
    assert ping_runtime() is None


def test_runtime_process_alive_rejects_invalid_and_foreign_pids():
    assert engine_module._runtime_process_alive(0) is False
    assert engine_module._runtime_process_alive(-5) is False
    assert engine_module._runtime_process_alive(True) is False
    # The test runner itself is alive, but it is not DOWNLY.exe, so a reused
    # PID can never be mistaken for the desktop engine.
    assert engine_module._runtime_process_alive(os.getpid()) is False


def test_ping_runtime_speaks_to_real_local_server(tmp_path, monkeypatch, server_factory):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    srv = server_factory(
        lambda method, path, body: (
            200,
            json.dumps(
                {
                    "status": "ok",
                    "service": "DOWNLY",
                    "version": "1.4.1",
                    "engine": {"yt_dlp_installed": True, "ffmpeg_available": True},
                }
            ).encode(),
            None,
        )
    )
    write_runtime(tmp_path, runtime_payload(url=srv.url, port=srv.port))
    handle = ping_runtime()
    assert handle is not None
    assert handle.url == srv.url
    assert srv.requests[0]["path"] == "/api/v1/health"


def test_sanitized_status_strips_paths_and_coerces_flags():
    health = {
        "status": "ok",
        "service": "DOWNLY",
        "engine": {
            "yt_dlp_installed": True,
            "ffmpeg_available": 0,
            "ffprobe_available": True,
            "js_runtime": "node",
            "ffmpeg_path": "C:\\secret\\ffmpeg.exe",
            "js_runtime_path": "C:\\secret\\node.exe",
        },
    }
    handle = RuntimeHandle(url="http://127.0.0.1:1", pid=1, started_at=0, version="1.4.1", health=health)
    status = _sanitized_status(handle, True)
    assert status == {
        "installed": True,
        "running": True,
        "version": "1.4.1",
        "engine": {"yt_dlp": True, "ffmpeg": False, "ffprobe": True, "js_runtime": "node"},
    }
    assert "secret" not in str(status)

    assert _sanitized_status(None, False) == {"installed": False, "running": False, "version": None}
    assert _sanitized_status(None, True) == {"installed": True, "running": False, "version": None}

    health["engine"]["js_runtime"] = "bash"
    assert _sanitized_status(handle, True)["engine"]["js_runtime"] is None


# ---------------------------------------------------------------- desktop exe
def test_is_valid_desktop_exe(tmp_path, monkeypatch):
    exe = tmp_path / "DOWNLY.exe"
    exe.write_bytes(b"MZ")
    assert is_valid_desktop_exe(exe) == exe
    assert is_valid_desktop_exe(str(exe)) == exe
    assert is_valid_desktop_exe(tmp_path / "other.exe") is None
    assert is_valid_desktop_exe(tmp_path / "DOWNLY.exe.missing") is None
    assert is_valid_desktop_exe("DOWNLY.exe") is None
    assert is_valid_desktop_exe(None) is None
    assert is_valid_desktop_exe(123) is None
    upper = tmp_path / "downly.exe"
    upper.write_bytes(b"MZ")
    assert is_valid_desktop_exe(upper) == upper


def test_find_desktop_exe_precedence_and_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.delenv("DOWNLY_EXE_PATH", raising=False)
    monkeypatch.setattr(engine_module, "_registry_desktop_candidates", lambda: [])

    assert find_desktop_exe() is None

    default_dir = tmp_path / "appdata" / "Programs" / "Downly"
    default_dir.mkdir(parents=True)
    default_exe = default_dir / "DOWNLY.exe"
    default_exe.write_bytes(b"MZ")
    assert find_desktop_exe() == default_exe

    config_exe = tmp_path / "configured" / "DOWNLY.exe"
    config_exe.parent.mkdir(parents=True)
    config_exe.write_bytes(b"MZ")
    config = tmp_path / "appdata" / "Downly" / "native-host" / "host-config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"desktop_exe": str(config_exe)}), encoding="utf-8")
    assert read_host_config()["desktop_exe"] == str(config_exe)
    assert find_desktop_exe() == config_exe

    env_exe = tmp_path / "env" / "DOWNLY.exe"
    env_exe.parent.mkdir(parents=True)
    env_exe.write_bytes(b"MZ")
    monkeypatch.setenv("DOWNLY_EXE_PATH", str(env_exe))
    assert find_desktop_exe() == env_exe

    monkeypatch.setenv("DOWNLY_EXE_PATH", str(tmp_path / "missing" / "DOWNLY.exe"))
    assert find_desktop_exe() == config_exe


def test_read_host_config_tolerates_garbage(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert read_host_config() == {}
    target = tmp_path / "Downly" / "native-host" / "host-config.json"
    target.parent.mkdir(parents=True)
    target.write_text("[1,2,3]", encoding="utf-8")
    assert read_host_config() == {}
    target.write_text("{bad", encoding="utf-8")
    assert read_host_config() == {}


def test_launch_desktop_maps_launch_failure(tmp_path):
    with pytest.raises(HostError) as excinfo:
        launch_desktop(tmp_path / "does-not-exist" / "DOWNLY.exe")
    assert excinfo.value.code == "desktop_start_failed"


def _fast_clock(monkeypatch):
    clock = {"now": 100.0}

    def monotonic():
        return clock["now"]

    def sleep(seconds):
        clock["now"] += max(float(seconds), 0.5)

    monkeypatch.setattr(engine_module.time, "monotonic", monotonic)
    monkeypatch.setattr(engine_module.time, "sleep", sleep)
    return clock


class FakeProc:
    def __init__(self, exit_after: int | None = None):
        self.polls = 0
        self.exit_after = exit_after

    def poll(self):
        self.polls += 1
        if self.exit_after is not None and self.polls > self.exit_after:
            return 1
        return None


def test_ensure_running_uses_live_runtime_without_launching(monkeypatch):
    handle = RuntimeHandle(url="http://127.0.0.1:1", pid=1, started_at=0, version="1.4.1", health={})
    monkeypatch.setattr(engine_module, "ping_runtime", lambda: handle)
    monkeypatch.setattr(engine_module, "find_desktop_exe", lambda: pytest.fail("should not search for the exe"))
    client = EngineClient()
    assert client.ensure_running() is handle


def test_ensure_running_reports_missing_desktop(monkeypatch):
    monkeypatch.setattr(engine_module, "ping_runtime", lambda: None)
    monkeypatch.setattr(engine_module, "find_desktop_exe", lambda: None)
    with pytest.raises(HostError) as excinfo:
        EngineClient().ensure_running()
    assert excinfo.value.code == "desktop_not_installed"


def test_ensure_running_launches_and_waits_for_health(monkeypatch, tmp_path):
    exe = tmp_path / "DOWNLY.exe"
    exe.write_bytes(b"MZ")
    _fast_clock(monkeypatch)
    handle = RuntimeHandle(url="http://127.0.0.1:1", pid=2, started_at=0, version="1.4.1", health={})
    pings = {"count": 0}

    def ping():
        pings["count"] += 1
        return handle if pings["count"] >= 3 else None

    launched = []
    monkeypatch.setattr(engine_module, "ping_runtime", ping)
    monkeypatch.setattr(engine_module, "find_desktop_exe", lambda: exe)
    monkeypatch.setattr(engine_module, "launch_desktop", lambda path: launched.append(path) or FakeProc())
    assert EngineClient(start_timeout=5.0).ensure_running() is handle
    assert launched == [exe]
    assert pings["count"] == 3


def test_ensure_running_reports_exited_or_slow_desktop(monkeypatch, tmp_path):
    exe = tmp_path / "DOWNLY.exe"
    exe.write_bytes(b"MZ")
    _fast_clock(monkeypatch)
    monkeypatch.setattr(engine_module, "ping_runtime", lambda: None)
    monkeypatch.setattr(engine_module, "find_desktop_exe", lambda: exe)

    monkeypatch.setattr(engine_module, "launch_desktop", lambda path: FakeProc(exit_after=0))
    with pytest.raises(HostError) as excinfo:
        EngineClient(start_timeout=10.0).ensure_running()
    assert excinfo.value.code == "desktop_start_failed"
    assert "exited" in excinfo.value.message

    monkeypatch.setattr(engine_module, "launch_desktop", lambda path: FakeProc(exit_after=None))
    with pytest.raises(HostError) as excinfo:
        EngineClient(start_timeout=2.0).ensure_running()
    assert excinfo.value.code == "desktop_start_failed"
    assert "in time" in excinfo.value.message


# --------------------------------------------------------------- EngineClient
def make_client(monkeypatch, **runtime_kwargs):
    client = EngineClient()
    handle = RuntimeHandle(
        url="http://127.0.0.1:43210", pid=1, started_at=0, version="1.4.1", health={}, **runtime_kwargs
    )
    require_calls = []

    def require_runtime(*, auto_start: bool = False):
        require_calls.append(auto_start)
        return handle

    monkeypatch.setattr(client, "_require_runtime", require_runtime)
    return client, require_calls


def test_require_runtime_behaviour(monkeypatch):
    _fast_clock(monkeypatch)
    handle = RuntimeHandle(url="http://127.0.0.1:1", pid=1, started_at=0, version="1.4.1", health={})
    client = EngineClient(start_timeout=1.0)

    monkeypatch.setattr(engine_module, "ping_runtime", lambda: None)
    with pytest.raises(HostError) as excinfo:
        client._require_runtime(auto_start=False)
    assert excinfo.value.code == "desktop_not_running"

    monkeypatch.setattr(engine_module, "ping_runtime", lambda: handle)
    assert client._require_runtime(auto_start=False) is handle

    monkeypatch.setattr(engine_module, "ping_runtime", lambda: None)
    monkeypatch.setattr(client, "ensure_running", lambda: handle)
    assert client._require_runtime(auto_start=True) is handle


def test_inspect_create_status_and_action_endpoints(monkeypatch):
    client, require_calls = make_client(monkeypatch)
    requests = []
    responses = []

    def fake_request(url, *, method="GET", body=None, timeout=12.0):
        requests.append({"url": url, "method": method, "body": body, "timeout": timeout})
        if not responses:
            return {"job_id": "job12345", "status": "running"}
        return responses.pop(0)

    monkeypatch.setattr(engine_module, "_request_json", fake_request)

    assert client.inspect_media("https://www.youtube.com/watch?v=x") == {
        "job_id": "job12345",
        "status": "running",
    }
    client.create_job("token.value")
    client.get_job("job12345", auto_start=True)
    client.pause_job("job12345")
    client.resume_job("job12345")
    client.cancel_job("job12345")
    client.retry_job("job12345")
    client.save_job("job12345", "Title", "youtube")
    client.open_entry("abc_-123")
    client.reveal_entry("abc_-123")
    client.open_folder()
    client.library(auto_start=False)

    assert require_calls == [True, True, True, True, True, True, True, True, True, True, True, False]
    assert requests[0] == {
        "url": "http://127.0.0.1:43210/api/v1/media/engine/inspect",
        "method": "POST",
        "body": {"url": "https://www.youtube.com/watch?v=x"},
        "timeout": 240.0,
    }
    assert requests[1]["url"].endswith("/api/v1/media/engine/jobs")
    assert requests[1]["method"] == "POST"
    assert requests[1]["body"] == {"token": "token.value"}
    assert requests[1]["timeout"] == 20.0
    assert requests[2]["url"].endswith("/api/v1/media/engine/jobs/job12345")
    assert requests[2]["method"] == "GET"
    assert requests[3]["url"].endswith("/api/v1/media/engine/jobs/job12345/pause")
    assert requests[3]["method"] == "POST"
    assert requests[4]["url"].endswith("/resume") and requests[4]["method"] == "POST"
    assert requests[5]["url"].endswith("/jobs/job12345") and requests[5]["method"] == "DELETE"
    assert requests[6]["url"].endswith("/retry") and requests[6]["method"] == "POST"
    assert requests[7]["url"].endswith("/save")
    assert requests[7]["body"] == {"title": "Title", "platform": "youtube"}
    assert requests[8]["url"].endswith("/api/v1/desktop/library/abc_-123/open")
    assert requests[8]["method"] == "POST"
    assert requests[9]["url"].endswith("/api/v1/desktop/library/abc_-123/reveal")
    assert requests[9]["method"] == "POST"
    assert requests[10]["url"].endswith("/api/v1/desktop/library/open-folder")
    assert requests[10]["method"] == "POST"
    assert requests[11]["url"].endswith("/api/v1/desktop/library")
    assert requests[11]["method"] == "GET"


def test_engine_api_rejects_bad_payloads_and_entry_ids(monkeypatch):
    client, _ = make_client(monkeypatch)
    monkeypatch.setattr(engine_module, "_request_json", lambda *a, **k: ["not", "a", "dict"])
    for call in (
        lambda: client.inspect_media("https://www.youtube.com/watch?v=x"),
        lambda: client.create_job("t"),
        lambda: client.get_job("job12345"),
        lambda: client.pause_job("job12345"),
        lambda: client.resume_job("job12345"),
        lambda: client.cancel_job("job12345"),
        lambda: client.retry_job("job12345"),
        lambda: client.save_job("job12345", "T", "youtube"),
        lambda: client.open_entry("abc"),
        lambda: client.reveal_entry("abc"),
        lambda: client.open_folder(),
        lambda: client.library(),
    ):
        with pytest.raises(HostError) as excinfo:
            call()
        assert excinfo.value.code == "backend_error"

    called = []
    monkeypatch.setattr(engine_module, "_request_json", lambda *a, **k: called.append(a) or {"ok": True})
    for bad in ("", "../secret", "a/b", "a b", "a" * 65, "abc?x=1", None):
        with pytest.raises(HostError) as excinfo:
            client.open_entry(bad)
        assert excinfo.value.code == "file_not_found"
        with pytest.raises(HostError) as excinfo:
            client.reveal_entry(bad)
        assert excinfo.value.code == "file_not_found"
    assert called == []
