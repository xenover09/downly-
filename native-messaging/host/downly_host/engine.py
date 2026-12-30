"""Client for the local DOWNLY desktop engine.

The host never opens a socket of its own. It reads the per-user runtime.json
written by the DOWNLY desktop launcher (after validating that it points at
127.0.0.1), talks to the existing local REST API, and can start the installed
DOWNLY.exe on demand when the user asks for something that needs the engine.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from . import paths
from .constants import (
    DESKTOP_START_TIMEOUT_SECONDS,
    HEALTH_CHECK_TIMEOUT_SECONDS,
    HTTP_TIMEOUT_SECONDS,
    INSPECT_TIMEOUT_SECONDS,
    SAVE_TIMEOUT_SECONDS,
)
from .errors import HostError
from .hostlog import log_event

_ENTRY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


def _build_opener() -> urllib.request.OpenerDirector:
    # Empty ProxyHandler: never send loopback requests through a system proxy.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


_OPENER = _build_opener()


def _request_json(
    url: str,
    *,
    method: str = "GET",
    body: Optional[dict[str, Any]] = None,
    timeout: float = HTTP_TIMEOUT_SECONDS,
) -> Any:
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    elif method in ("POST", "PUT", "PATCH"):
        data = b""
    else:
        data = None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raw = b""
        try:
            raw = exc.read(64 * 1024)
        except Exception:  # pragma: no cover - defensive
            pass
        payload: Any = None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = None
        if isinstance(payload, dict):
            code = str(payload.get("code") or "backend_error")[:80]
            message = str(payload.get("message") or f"DOWNLY returned HTTP {exc.code}.")[:500]
            detail = payload.get("detail")
            detail_text = str(detail)[:500] if detail else None
            raise HostError(code, message, detail=detail_text, http_status=exc.code) from exc
        raise HostError(
            "backend_error",
            f"DOWNLY returned HTTP {exc.code}.",
            http_status=exc.code,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError):
            raise HostError(
                "desktop_timeout",
                "DOWNLY Desktop took too long to respond.",
                detail=type(reason).__name__,
            ) from exc
        raise HostError(
            "desktop_unreachable",
            "Could not reach DOWNLY Desktop on this PC.",
            detail=type(reason).__name__,
        ) from exc
    if len(raw) > _MAX_RESPONSE_BYTES:
        raise HostError("backend_error", "DOWNLY returned an oversized response.")
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HostError("backend_error", "DOWNLY returned an invalid response.") from exc


# --------------------------------------------------------------------- runtime
@dataclass(frozen=True)
class RuntimeHandle:
    url: str
    pid: int
    started_at: int
    version: str
    health: dict[str, Any]


def read_runtime_file() -> Optional[dict[str, Any]]:
    try:
        raw = paths.runtime_file().read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    url = data.get("url")
    pid = data.get("pid")
    if not isinstance(url, str) or not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    parsed = urllib.parse.urlparse(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None or not (1 <= port <= 65535):
        return None
    if "port" in data:
        declared_port = data.get("port")
        if isinstance(declared_port, bool) or not isinstance(declared_port, int) or declared_port != port:
            return None
    started = data.get("started_at")
    version = data.get("version")
    return {
        "url": f"http://127.0.0.1:{port}",
        "pid": pid,
        "started_at": int(started) if isinstance(started, (int, float)) else 0,
        "version": str(version) if isinstance(version, str) else "",
    }


def _runtime_process_alive(pid: int) -> bool:
    """Return True only when ``pid`` is a live ``DOWNLY.exe`` process.

    A busy engine can miss the 2 s health check while it is finalizing media.
    Windows can also take about 2 s to refuse a closed loopback port, so a
    timeout alone cannot tell "busy engine" from "stale runtime.json". Checking
    the recorded PID resolves that: only a live DOWNLY process is treated as a
    busy engine; a dead PID means the runtime file is stale and the engine may
    be auto-started again.
    """
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        WAIT_TIMEOUT = 0x00000102
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            if kernel32.WaitForSingleObject(handle, 0) != WAIT_TIMEOUT:
                return False
            size = wintypes.DWORD(1024)
            buffer = ctypes.create_unicode_buffer(1024)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return False
            return os.path.basename(buffer.value).lower() == "downly.exe"
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


def ping_runtime() -> Optional[RuntimeHandle]:
    info = read_runtime_file()
    if not info:
        return None
    try:
        health = _request_json(info["url"] + "/api/v1/health", timeout=HEALTH_CHECK_TIMEOUT_SECONDS)
    except HostError as exc:
        if exc.code == "desktop_timeout" and _runtime_process_alive(info["pid"]):
            # The engine process is alive but did not answer the health check
            # in time, which happens while it is busy inspecting or finalizing
            # media. Report it as running (without engine diagnostics) so the
            # extension does not launch a second desktop window for an engine
            # that is already alive.
            return RuntimeHandle(
                url=info["url"],
                pid=info["pid"],
                started_at=info["started_at"],
                version=info["version"],
                health={},
            )
        return None
    if not isinstance(health, dict):
        return None
    if health.get("status") != "ok" or str(health.get("service", "")).upper() != "DOWNLY":
        return None
    return RuntimeHandle(
        url=info["url"],
        pid=info["pid"],
        started_at=info["started_at"],
        version=str(health.get("version") or info["version"] or ""),
        health=health,
    )


# ------------------------------------------------------------------ discovery
def is_valid_desktop_exe(path: Any) -> Optional[Path]:
    if not path:
        return None
    try:
        candidate = Path(str(path)).expanduser()
        if not candidate.is_absolute():
            return None
        if candidate.name.lower() != "downly.exe":
            return None
        if not candidate.is_file():
            return None
        return candidate
    except (OSError, ValueError):
        return None


def read_host_config() -> dict[str, Any]:
    try:
        data = json.loads(paths.host_config_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _registry_desktop_candidates() -> list[Path]:
    if os.name != "nt":  # pragma: no cover - Windows is the target platform
        return []
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return []
    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    candidates: list[Path] = []
    for root, subkey in roots:
        try:
            parent = winreg.OpenKey(root, subkey)
        except OSError:
            continue
        with parent:
            try:
                count = winreg.QueryInfoKey(parent)[0]
            except OSError:
                continue
            for index in range(count):
                try:
                    name = winreg.EnumKey(parent, index)
                    child = winreg.OpenKey(parent, name)
                except OSError:
                    continue
                values: dict[str, str] = {}
                with child:
                    for value_name in ("DisplayName", "InstallLocation", "DisplayIcon", "Inno Setup: App Path"):
                        try:
                            value, _kind = winreg.QueryValueEx(child, value_name)
                            if isinstance(value, str):
                                values[value_name] = value
                        except OSError:
                            pass
                display = values.get("DisplayName", "").lower()
                location = values.get("InstallLocation", "")
                if "downly" not in display and "downly" not in name.lower() and "downly" not in location.lower():
                    continue
                for raw in (location, values.get("Inno Setup: App Path", "")):
                    if raw.strip():
                        candidates.append(Path(raw.strip().strip('"')) / "DOWNLY.exe")
                icon = values.get("DisplayIcon", "")
                if icon:
                    icon_path = icon.split(",")[0].strip().strip('"')
                    if icon_path:
                        candidate = Path(icon_path)
                        if candidate.name.lower() == "downly.exe":
                            candidates.append(candidate)
                        else:
                            candidates.append(candidate.parent / "DOWNLY.exe")
    return candidates


def find_desktop_exe(config: Optional[dict[str, Any]] = None) -> Optional[Path]:
    config = config if config is not None else read_host_config()
    candidates: list[Any] = []
    env_override = os.environ.get("DOWNLY_EXE_PATH")
    if env_override:
        candidates.append(env_override)
    if isinstance(config.get("desktop_exe"), str):
        candidates.append(config["desktop_exe"])
    candidates.append(paths.local_app_data() / "Programs" / "Downly" / "DOWNLY.exe")
    for candidate in candidates:
        resolved = is_valid_desktop_exe(candidate)
        if resolved:
            return resolved
    for candidate in _registry_desktop_candidates():
        resolved = is_valid_desktop_exe(candidate)
        if resolved:
            return resolved
    return None


def launch_desktop(exe_path: Path) -> subprocess.Popen:
    kwargs: dict[str, Any] = {
        "cwd": str(exe_path.parent),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    try:
        return subprocess.Popen([str(exe_path)], **kwargs)
    except OSError as exc:
        raise HostError(
            "desktop_start_failed",
            "DOWNLY Desktop could not be started.",
            detail=type(exc).__name__,
        ) from exc


def _sanitized_status(handle: Optional[RuntimeHandle], installed: bool) -> dict[str, Any]:
    if handle is None:
        return {"installed": installed, "running": False, "version": None}
    engine_info = handle.health.get("engine")
    engine_summary: dict[str, Any] = {}
    if isinstance(engine_info, dict):
        engine_summary = {
            "yt_dlp": bool(engine_info.get("yt_dlp_installed")),
            "ffmpeg": bool(engine_info.get("ffmpeg_available")),
            "ffprobe": bool(engine_info.get("ffprobe_available")),
            "js_runtime": engine_info.get("js_runtime") if engine_info.get("js_runtime") in ("node", "deno", "bun") else None,
        }
    status: dict[str, Any] = {
        "installed": True,
        "running": True,
        "version": handle.version or None,
    }
    if engine_summary:
        status["engine"] = engine_summary
    return status


class EngineClient:
    """High-level wrapper around the existing DOWNLY local REST API."""

    def __init__(self, *, start_timeout: float = DESKTOP_START_TIMEOUT_SECONDS, poll_interval: float = 0.25) -> None:
        self.start_timeout = start_timeout
        self.poll_interval = poll_interval

    # ------------------------------------------------------------- lifecycle
    def status(self) -> dict[str, Any]:
        handle = ping_runtime()
        if handle is not None:
            return _sanitized_status(handle, True)
        return _sanitized_status(None, find_desktop_exe() is not None)

    def ensure_running(self) -> RuntimeHandle:
        handle = ping_runtime()
        if handle is not None:
            return handle
        exe = find_desktop_exe()
        if exe is None:
            raise HostError(
                "desktop_not_installed",
                "DOWNLY Desktop is not installed on this PC.",
                detail="Install DOWNLY for Windows, then try again.",
            )
        log_event("Starting DOWNLY Desktop on demand")
        proc = launch_desktop(exe)
        deadline = time.monotonic() + max(1.0, self.start_timeout)
        exited_at: Optional[float] = None
        while time.monotonic() < deadline:
            handle = ping_runtime()
            if handle is not None:
                log_event("DOWNLY Desktop local engine is ready")
                return handle
            code = proc.poll()
            if code is not None:
                if exited_at is None:
                    exited_at = time.monotonic()
                elif time.monotonic() - exited_at > 3.0:
                    raise HostError(
                        "desktop_start_failed",
                        "DOWNLY Desktop exited before its local engine became ready.",
                        detail="Open DOWNLY manually to see the error, then try again.",
                    )
            time.sleep(self.poll_interval)
        raise HostError(
            "desktop_start_failed",
            "DOWNLY Desktop did not finish starting in time.",
            detail="Open DOWNLY manually and try again.",
        )

    def start_desktop(self) -> dict[str, Any]:
        handle = self.ensure_running()
        return _sanitized_status(handle, True)

    def _require_runtime(self, *, auto_start: bool) -> RuntimeHandle:
        if auto_start:
            return self.ensure_running()
        handle = ping_runtime()
        if handle is None:
            raise HostError(
                "desktop_not_running",
                "DOWNLY Desktop is not running.",
                detail="Start DOWNLY Desktop and try again.",
            )
        return handle

    # ------------------------------------------------------------- API calls
    def inspect_media(self, url: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(
            handle.url + "/api/v1/media/engine/inspect",
            method="POST",
            body={"url": url},
            timeout=INSPECT_TIMEOUT_SECONDS,
        )
        if not isinstance(result, dict):
            raise HostError("backend_error", "DOWNLY returned an invalid inspection result.")
        return result

    def create_job(self, token: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(
            handle.url + "/api/v1/media/engine/jobs",
            method="POST",
            body={"token": token},
            timeout=20.0,
        )
        return self._expect_dict(result, "download job")

    @staticmethod
    def _expect_dict(result: Any, label: str) -> dict[str, Any]:
        if not isinstance(result, dict):
            raise HostError("backend_error", f"DOWNLY returned an invalid {label}.")
        return result

    def get_job(self, job_id: str, *, auto_start: bool = False) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=auto_start)
        result = _request_json(handle.url + f"/api/v1/media/engine/jobs/{job_id}", timeout=10.0)
        return self._expect_dict(result, "download status")

    def pause_job(self, job_id: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(handle.url + f"/api/v1/media/engine/jobs/{job_id}/pause", method="POST", timeout=15.0)
        return self._expect_dict(result, "download status")

    def resume_job(self, job_id: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(handle.url + f"/api/v1/media/engine/jobs/{job_id}/resume", method="POST", timeout=15.0)
        return self._expect_dict(result, "download status")

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(handle.url + f"/api/v1/media/engine/jobs/{job_id}", method="DELETE", timeout=15.0)
        return self._expect_dict(result, "download status")

    def retry_job(self, job_id: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(handle.url + f"/api/v1/media/engine/jobs/{job_id}/retry", method="POST", timeout=15.0)
        return self._expect_dict(result, "download status")

    def save_job(self, job_id: str, title: str, platform: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(
            handle.url + f"/api/v1/media/engine/jobs/{job_id}/save",
            method="POST",
            body={"title": title, "platform": platform},
            timeout=SAVE_TIMEOUT_SECONDS,
        )
        return self._expect_dict(result, "saved download")

    def library(self, *, auto_start: bool = True) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=auto_start)
        result = _request_json(handle.url + "/api/v1/desktop/library", timeout=10.0)
        return self._expect_dict(result, "download library")

    def _entry_path(self, entry_id: str, suffix: str) -> str:
        if not isinstance(entry_id, str) or not _ENTRY_ID_RE.match(entry_id):
            raise HostError("file_not_found", "Saved file reference is invalid.")
        return "/api/v1/desktop/library/" + urllib.parse.quote(entry_id, safe="") + suffix

    def open_entry(self, entry_id: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(handle.url + self._entry_path(entry_id, "/open"), method="POST", timeout=15.0)
        return self._expect_dict(result, "open result")

    def reveal_entry(self, entry_id: str) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(handle.url + self._entry_path(entry_id, "/reveal"), method="POST", timeout=15.0)
        return self._expect_dict(result, "reveal result")

    def open_folder(self) -> dict[str, Any]:
        handle = self._require_runtime(auto_start=True)
        result = _request_json(handle.url + "/api/v1/desktop/library/open-folder", method="POST", timeout=15.0)
        return self._expect_dict(result, "open folder result")
