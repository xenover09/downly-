"""Windows desktop launcher for DOWNLY.

Runs the FastAPI backend and the pre-built React frontend from a single local
process, binds to loopback only, wires up the bundled FFmpeg/Node.js
runtimes, and shows the UI in a native app window (pywebview/WebView2).
The system browser is only a last-resort fallback when the native window
cannot be created. Intended to be packaged with PyInstaller; also works
from a source checkout for development/testing.
"""

from __future__ import annotations

import argparse
import ctypes
import html
import json
import logging
import logging.handlers
import os
import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import uvicorn
from fastapi import FastAPI
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from app.core.config import Settings
from app.main import create_app
from app.services.desktop_library import downloads_directory
from app.version import APP_VERSION

APP_NAME = "Downly"
HOST = "127.0.0.1"
MUTEX_NAME = "Local\\DOWNLY.Desktop.SingleInstance"
ERROR_ALREADY_EXISTS = 183

logger = logging.getLogger("downly.desktop")


# --------------------------------------------------------------------- paths
def bundle_root() -> Path:
    """Return the directory that contains bundled data files."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    """Per-user application data directory (logs, runtime metadata)."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def runtime_file() -> Path:
    return data_dir() / "runtime.json"


# WebView2 GPU compositing paints a pure-black window on some
# drivers/machines even though JS runs (heartbeat arrives, nothing
# paints). Force software rendering. pywebview 6.2.1 edgechromium.py:82
# hardcodes props.AdditionalBrowserArguments='--disable-features=
# ElasticOverscroll' and offers no settings hook for extra args, so the
# supported route is the WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS env var,
# which Microsoft documents as replacing the corresponding environment
# parameter (ignored only for elevated processes).
SOFTWARE_RENDER_ARGS = (
    "--disable-gpu --disable-gpu-compositing "
    "--use-angle=swiftshader --disable-features=UseSkiaRenderer"
)


def build_browser_args(existing: str) -> str:
    """Merge software-rendering flags into existing browser arguments."""
    args = existing.split()
    for flag in SOFTWARE_RENDER_ARGS.split():
        key = flag.split("=")[0]
        if not any(a.split("=")[0] == key for a in args):
            args.append(flag)
    return " ".join(args)


def paint_marker_path() -> Path:
    return data_dir() / "paint_pending.json"


def check_and_set_paint_marker() -> bool:
    """Return True if a previous launch never confirmed painting.

    Sets the marker for this launch; it is cleared only after the app
    heartbeat plus a requestAnimationFrame paint heartbeat arrive.
    A stale marker means last time the window stayed black, so this
    launch should offer the browser instead of repeating the failure.
    """
    path = paint_marker_path()
    stale = path.exists()
    try:
        path.write_text(json.dumps({"started": time.time()}), encoding="utf-8")
    except OSError:
        logger.warning("Could not write paint marker", exc_info=True)
    return stale


def clear_paint_marker() -> None:
    try:
        paint_marker_path().unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not clear paint marker", exc_info=True)


def icon_path() -> Optional[Path]:
    candidate = bundle_root() / "downly.ico"
    return candidate if candidate.is_file() else None


def frontend_dir() -> Path:
    bundled = bundle_root() / "frontend_dist"
    if bundled.is_dir():
        return bundled
    return bundle_root() / "frontend" / "dist"


def bundled_bin_dir() -> Path:
    bundled = bundle_root() / "bin"
    if bundled.is_dir():
        return bundled
    return bundle_root() / "vendor" / "bin"


# ------------------------------------------------------------------- logging
def _ensure_std_streams() -> None:
    """Windowed PyInstaller builds have no console; provide safe streams."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115


def configure_desktop_logging() -> Path:
    """Log to a rotating file because the packaged app has no console."""
    log_dir = data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "downly.log"

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.handlers.RotatingFileHandler(
        log_path,
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    )
    root.setLevel(logging.INFO)
    root.addHandler(handler)

    for noisy in ("httpx", "httpcore", "uvicorn.access", "yt_dlp"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return log_path


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def show_message(title: str, message: str, *, error: bool = False) -> None:
    if os.name != "nt":
        logger.info("%s: %s", title, message)
        return
    flags = 0x00000010 if error else 0x00000040
    try:
        ctypes.windll.user32.MessageBoxW(None, message, title, flags)
    except Exception:  # pragma: no cover - defensive
        logger.info("%s: %s", title, message)


WEBVIEW2_DOWNLOAD_URL = "https://developer.microsoft.com/en-us/microsoft-edge/webview2/"
_WEBVIEW2_CLIENT_GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def ask_yes_no(title: str, message: str) -> bool:
    """Native Yes/No dialog; returns True when the user picks Yes."""
    if os.name != "nt":
        logger.info("%s: %s", title, message)
        return False
    # MB_YESNO | MB_ICONINFORMATION
    try:
        result = ctypes.windll.user32.MessageBoxW(None, message, title, 0x00000004 | 0x00000040)
    except Exception:  # pragma: no cover - defensive
        logger.info("%s: %s", title, message)
        return False
    return result == 6  # IDYES


def webview2_version() -> str:
    """Installed Edge WebView2 runtime version ('' when unknown/missing)."""
    if os.name != "nt":
        return "n/a (non-Windows)"
    try:
        import winreg
    except ImportError:
        return ""
    key_path = rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_CLIENT_GUID}"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for path in (key_path, key_path.replace(r"SOFTWARE\WOW6432Node", "SOFTWARE")):
            try:
                with winreg.OpenKey(hive, path) as key:
                    version, _ = winreg.QueryValueEx(key, "pv")
                if version and str(version) != "0.0.0.0":
                    return str(version)
            except OSError:
                continue
    return ""


def is_webview2_installed() -> bool:
    """Check the Edge WebView2 runtime registration (Windows only).

    The runtime registers its version under the EdgeUpdate Clients key in
    either HKLM (per-machine) or HKCU (per-user). Non-Windows platforms
    return True so the native window attempt is not blocked there.
    """
    if os.name != "nt":
        return True
    try:
        import winreg
    except ImportError:  # pragma: no cover - Windows always ships winreg
        return True
    key_path = rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_CLIENT_GUID}"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for path in (key_path, key_path.replace(r"SOFTWARE\WOW6432Node", "SOFTWARE")):
            try:
                with winreg.OpenKey(hive, path) as key:
                    version, _ = winreg.QueryValueEx(key, "pv")
                if version and str(version) != "0.0.0.0":
                    return True
            except OSError:
                continue
    return False


# -------------------------------------------------------------- single instance
def acquire_single_instance() -> Optional[int]:
    """Return a mutex handle, or None when another instance is already running."""
    if os.name != "nt":
        return 0
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return 0
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return int(handle)


def verify_frontend(url: str, timeout: float = 5.0) -> tuple[bool, str]:
    """Check the local server really serves the UI shell and its assets.

    A window pointed at a dead/stale server (or a package missing its
    frontend) otherwise shows as a pure black frameless window with no
    controls. Returns (ok, human-readable detail for the log/dialog).
    """
    import re

    try:
        with httpx.Client(trust_env=False, timeout=timeout) as client:
            index = client.get(f"{url}/")
            if index.status_code != 200:
                return False, f"GET / returned HTTP {index.status_code}"
            if 'id="root"' not in index.text:
                return False, "index page has no app root element"
            assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', index.text)
            if not assets:
                return False, "index page references no JS/CSS assets"
            for asset in assets:
                response = client.get(f"{url}{asset}")
                if response.status_code != 200 or not response.content:
                    return False, f"GET {asset} returned HTTP {response.status_code}"
    except httpx.HTTPError as exc:
        return False, f"local server unreachable: {exc}"
    return True, f"UI shell + {len(assets)} assets OK"


def focus_window_by_pid(pid: int) -> bool:
    """Bring the existing DOWNLY window (owned by ``pid``) to the foreground."""
    if os.name != "nt" or pid <= 0:
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL

        found: list[int] = []

        def _callback(hwnd, _lparam):  # noqa: ANN001
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid and user32.IsWindowVisible(hwnd):
                found.append(int(hwnd))
                return False
            return True

        user32.EnumWindows(enum_proc(_callback), 0)
        if not found:
            return False
        hwnd = found[0]
        user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)  # SW_RESTORE / SW_SHOW
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        logger.debug("Could not focus existing window for pid %s", pid, exc_info=True)
        return False


def open_existing_instance(timeout: float = 12.0, log_path: Optional[Path] = None) -> None:
    """Focus the already-running instance, waiting briefly if it is still booting."""
    deadline = time.monotonic() + timeout
    info: dict[str, Any] = {}
    url = ""
    while time.monotonic() < deadline:
        try:
            loaded = json.loads(runtime_file().read_text(encoding="utf-8"))
            info = loaded if isinstance(loaded, dict) else {}
            url = str(info.get("url") or "")
        except (OSError, ValueError, TypeError):
            info, url = {}, ""
        if url.startswith(f"http://{HOST}:"):
            break
        time.sleep(0.25)
    running_version = str(info.get("version") or "")
    if running_version and running_version != APP_VERSION:
        # An older DOWNLY is still running (e.g. in the tray) after an
        # upgrade: opening it would silently keep using the old version.
        logger.warning("Running instance is v%s, this launcher is v%s", running_version, APP_VERSION)
        show_message(
            APP_NAME,
            f"An older DOWNLY (v{running_version}) is still running, so the new "
            f"version (v{APP_VERSION}) cannot start yet.\n\n"
            "Right-click the DOWNLY tray icon, choose Quit DOWNLY, then start "
            "DOWNLY again.",
            error=True,
        )
        return
    if url.startswith(f"http://{HOST}:"):
        # Never point a frameless window at a dead server: that is exactly
        # the pure-black window users reported after upgrades, when
        # runtime.json still named a port whose server was gone.
        ok, detail = verify_frontend(url)
        logger.info("Existing instance check %s -> ok=%s (%s)", url, ok, detail)
        if not ok:
            try:
                runtime_file().unlink()
            except OSError:
                pass
            show_message(
                APP_NAME,
                "DOWNLY is already running but its window is not responding.\n\n"
                "Right-click the DOWNLY tray icon, choose Quit DOWNLY, then "
                "start DOWNLY again.",
                error=True,
            )
            return
        # Restore and focus the window that already exists instead of opening
        # a second WebView against the same local server.
        try:
            existing_pid = int(info.get("pid") or 0)
        except (TypeError, ValueError):
            existing_pid = 0
        if focus_window_by_pid(existing_pid):
            logger.info("Focused existing DOWNLY window (pid=%s)", existing_pid)
            return
        # Window was closed to the tray / destroyed: open a new window that
        # talks to the already-running server. Closing it does not stop the
        # server, which belongs to the first instance.
        logger.info("Existing window not found; opening a new window for the running server")
        if not run_app_window(url, log_path=log_path):
            logger.warning("Native window unavailable; falling back to the browser")
            webbrowser.open(url)


# ------------------------------------------------------------------ runtime env
def prepare_runtime_environment() -> Path:
    """Prefer bundled binaries for FFmpeg and Node.js."""
    bin_dir = bundled_bin_dir()
    if not bin_dir.is_dir():
        logger.warning("Bundled bin directory not found: %s", bin_dir)
        return bin_dir

    os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    ffmpeg = bin_dir / "ffmpeg.exe"
    if ffmpeg.is_file():
        os.environ["FFMPEG_PATH"] = str(ffmpeg)
        os.environ["FFMPEG_LOCATION"] = str(ffmpeg)
    ffprobe = bin_dir / "ffprobe.exe"
    if ffprobe.is_file():
        os.environ["FFPROBE_PATH"] = str(ffprobe)
    logger.info("Using bundled binaries from %s", bin_dir)
    return bin_dir


def build_desktop_settings(port: int, bin_dir: Path) -> Settings:
    overrides: dict[str, Any] = {
        "app_env": "production",
        "cors_origins": f"http://{HOST}:{port},http://localhost:{port}",
        "downly_signing_secret": secrets.token_hex(32),
        "trust_proxy_headers": False,
        # Loopback-only desktop app keeps the local yt-dlp engine available for learning.
        "enable_engine_api": True,
        "desktop_mode": True,
        # The user's own PC is not a shared server: allow large downloads (2 GB)
        # instead of the 200 MB public-server cap that made long videos fail.
        "max_download_size_mb": 2048,
    }
    ffmpeg = bin_dir / "ffmpeg.exe"
    if ffmpeg.is_file():
        overrides["ffmpeg_location"] = str(ffmpeg)
    ffprobe = bin_dir / "ffprobe.exe"
    if ffprobe.is_file():
        overrides["ffprobe_location"] = str(ffprobe)
    return Settings(**overrides)


# ---------------------------------------------------------------- static files
class SPAStaticFiles(StaticFiles):
    """Serve the Vite build and fall back to index.html for client routes."""

    async def get_response(self, path: str, scope):  # type: ignore[override]
        # Starlette normalizes paths with the host separator, so convert to
        # forward slashes before matching routes and file extensions.
        normalized = path.replace("\\", "/")
        # Never let unknown API routes fall through to the SPA shell.
        if normalized == "api" or normalized.startswith("api/"):
            raise StarletteHTTPException(status_code=404)
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or Path(normalized).suffix:
                raise
            response = await super().get_response("index.html", scope)

        if normalized in ("", ".", "index.html"):
            response.headers["Cache-Control"] = "no-store"
        elif normalized.startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def create_desktop_app(settings: Settings, dist_dir: Path) -> FastAPI:
    app = create_app(settings=settings)
    # DNS-rebinding protection: only loopback host names are accepted.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])

    if dist_dir.is_dir():
        app.mount("/", SPAStaticFiles(directory=str(dist_dir), html=True), name="frontend")
    else:
        logger.error("Frontend build not found at %s", dist_dir)

        @app.get("/")
        def _frontend_missing() -> dict[str, str]:
            return {"error": "Frontend build is missing from this package."}

    return app


# ------------------------------------------------------------------- lifecycle
def pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


def wait_until_ready(url: str, timeout: float = 45.0) -> bool:
    deadline = time.monotonic() + timeout
    with httpx.Client(trust_env=False, timeout=1.0) as client:
        while time.monotonic() < deadline:
            try:
                if client.get(f"{url}/api/v1/health").status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
            time.sleep(0.15)
    return False


def write_runtime_file(port: int, url: str) -> None:
    payload = {
        "pid": os.getpid(),
        "port": port,
        "url": url,
        "started_at": int(time.time()),
        "version": APP_VERSION,
    }
    target = runtime_file()
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(temp, target)


def remove_runtime_file() -> None:
    try:
        info = json.loads(runtime_file().read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return
    if info.get("pid") == os.getpid():
        try:
            runtime_file().unlink()
        except OSError:
            pass


def start_server(app: FastAPI, port: int) -> tuple[uvicorn.Server, threading.Thread]:
    config = uvicorn.Config(
        app,
        host=HOST,
        port=port,
        log_level="info",
        log_config=None,
        access_log=False,
        lifespan="on",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="downly-server", daemon=True)
    thread.start()
    return server, thread


class AppWindow:
    """Handle to the native pywebview window (created on the main thread)."""

    def __init__(self) -> None:
        self.window: Any = None
        self._lock = threading.Lock()

    def attach(self, window: Any) -> None:
        with self._lock:
            self.window = window

    def show(self) -> bool:
        with self._lock:
            window = self.window
        if window is None:
            return False
        try:
            window.restore()
        except Exception:
            pass
        try:
            window.show()
            return True
        except Exception:
            logger.exception("Could not show the DOWNLY window")
            return False

    def destroy(self) -> None:
        with self._lock:
            window = self.window
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass


class WindowApi:
    """JS API exposed to the frontend as ``window.pywebview.api``.

    The window is frameless (no native title bar), so the app header renders
    its own minimize / maximize-restore / close buttons and calls these.
    Only public methods are exposed to JavaScript; the window handle itself
    is kept in a private attribute so pywebview never tries to serialize it.
    """

    def __init__(self, url: str = "") -> None:
        self._window: Any = None
        self._maximized = False
        self._lock = threading.Lock()
        self._url = url
        # Set by JS (splash page, then the real app) so a watchdog can tell
        # "WebView2 painted and ran JS" apart from a black window. Private on
        # purpose: pywebview exposes public attributes to window.pywebview.api.
        self._splash_ready = threading.Event()
        self._app_ready = threading.Event()
        self._paint_ready = threading.Event()
        self._created_at = time.monotonic()

    def window_mode(self) -> str:
        """'frameless' = no OS title bar; frontend shows custom controls."""
        return "frameless"

    def ui_ready(self, source: str = "app") -> None:
        """Heartbeat from JS: the page loaded and JavaScript is running."""
        logger.info("UI heartbeat received from %s after %.1fs",
                    source, time.monotonic() - self._created_at)
        if source == "splash":
            self._splash_ready.set()
        elif source == "paint":
            self._paint_ready.set()
        else:
            self._app_ready.set()

    def open_in_browser(self) -> None:
        if self._url:
            webbrowser.open(self._url)

    def _attach(self, window: Any) -> None:
        with self._lock:
            self._window = window
        # Keep the maximized flag in sync when the user maximizes/restores
        # through the OS (e.g. Win+Up, drag to top edge, double-click).
        events = getattr(window, "events", None)
        if events is not None:
            try:
                events.maximized += lambda: self._set_maximized(True)
                events.restored += lambda: self._set_maximized(False)
            except Exception:
                logger.debug("Window maximize events unavailable", exc_info=True)

    def _set_maximized(self, value: bool) -> None:
        with self._lock:
            self._maximized = value

    def _get_window(self) -> Any:
        with self._lock:
            return self._window

    def minimize(self) -> None:
        window = self._get_window()
        if window is not None:
            window.minimize()

    def toggle_maximize(self) -> bool:
        """Maximize or restore the window; returns the new maximized state."""
        window = self._get_window()
        if window is None:
            return False
        with self._lock:
            maximized = self._maximized
        if maximized:
            window.restore()
            self._set_maximized(False)
            return False
        window.maximize()
        self._set_maximized(True)
        return True

    def is_maximized(self) -> bool:
        with self._lock:
            return self._maximized

    def close(self) -> None:
        window = self._get_window()
        if window is not None:
            window.destroy()


def splash_html(log_path: Optional[Path] = None) -> str:
    """Visible loading page shown before the real UI navigates in.

    Branded to match the dark DOWNLY UI (no white flash), draggable and
    closable, reports a JS heartbeat, and can turn into a clear error page
    with a browser-fallback button. All calls into pywebview's API are
    feature-detected because the API is injected asynchronously.
    """
    log_line = (
        f"<p class='log'>Log: {html.escape(str(log_path))}</p>" if log_path else ""
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Downly</title><style>
  *{{box-sizing:border-box}}
  html,body{{height:100%}}
  body{{margin:0;display:flex;flex-direction:column;color-scheme:dark;
  font-family:'Segoe UI Variable Text','Segoe UI',system-ui,sans-serif;
  background:
    radial-gradient(900px 520px at 12% -8%,rgba(124,92,252,.28),transparent 60%),
    radial-gradient(760px 460px at 92% 108%,rgba(34,211,238,.16),transparent 60%),
    #070913;
  color:#f8fafc;user-select:none}}
  header{{display:flex;justify-content:flex-end;padding:10px 12px}}
  button{{background:#101528;color:#f8fafc;border:1px solid #212b47;
  border-radius:10px;padding:7px 15px;cursor:pointer;font-size:13px;
  transition:background .15s ease,border-color .15s ease}}
  button:hover{{background:#151c33;border-color:rgba(124,92,252,.55)}}
  #close{{width:40px;height:32px;padding:0;display:inline-flex;align-items:center;
  justify-content:center;font-size:14px}}
  #close:hover{{background:#dc2626;border-color:#dc2626;color:#fff}}
  main{{flex:1;display:flex;flex-direction:column;align-items:center;
  justify-content:center;gap:16px;padding:24px 24px 72px;text-align:center}}
  .logo{{font-size:38px;font-weight:800;letter-spacing:.14em;line-height:1}}
  .logo span{{background:linear-gradient(100deg,#8b6cff 0%,#b79cff 45%,#22d3ee 100%);
  -webkit-background-clip:text;background-clip:text;color:transparent}}
  .sub{{color:#9aa7c2;font-size:14px;max-width:540px;line-height:1.55}}
  .spin{{width:34px;height:34px;border-radius:50%;border:3px solid rgba(148,163,184,.18);
  border-top-color:#7c5cfc;border-right-color:#22d3ee;animation:s .85s linear infinite}}
  @keyframes s{{to{{transform:rotate(360deg)}}}}
  .log{{color:#6f7d99;font-size:12px;word-break:break-all;max-width:620px}}
  .row{{display:flex;gap:10px;flex-wrap:wrap;justify-content:center}}
  #error{{display:none;background:transparent}} #error .logo{{font-size:26px;letter-spacing:.02em;color:#f8fafc}}
  #error .logo span{{background:none;color:#ff6b6b;-webkit-text-fill-color:#ff6b6b}}
</style></head><body>
<header class="pywebview-drag-region"><button id="close" title="Close" aria-label="Close">&#10005;</button></header>
<main id="loading" class="pywebview-drag-region">
  <div class="logo">DOWN<span>LY</span></div><div class="spin"></div>
  <div class="sub">Starting Downly v{APP_VERSION}&hellip;</div>{log_line}
</main>
<main id="error">
  <div class="logo">Downly <span>could not load</span></div>
  <div class="sub" id="error-text">The app window could not load its interface.</div>
  {log_line}
  <div class="row"><button id="browser">Open in browser instead</button>
  <button id="close2">Close</button></div>
</main>
<script>
  function downlyApi(){{ return (window.pywebview && window.pywebview.api) || null; }}
  function beat(){{
    var a = downlyApi();
    if (a && typeof a.ui_ready === 'function') {{
      try {{ a.ui_ready('splash'); return true; }} catch (e) {{}}
    }}
    return false;
  }}
  if (!beat()) {{
    window.addEventListener('pywebviewready', beat);
    var tries = 0;
    var timer = setInterval(function() {{
      if (beat() || ++tries > 300) clearInterval(timer);
    }}, 100);
  }}
  function closeWin(){{ var a = downlyApi(); if (a && typeof a.close === 'function') a.close(); }}
  document.getElementById('close').onclick = closeWin;
  document.getElementById('close2').onclick = closeWin;
  document.getElementById('browser').onclick = function(){{
    var a = downlyApi(); if (a && typeof a.open_in_browser === 'function') a.open_in_browser();
  }};
  window.__downlyError = function(msg){{
    document.getElementById('loading').style.display = 'none';
    document.getElementById('error').style.display = 'flex';
    if (msg) document.getElementById('error-text').textContent = msg;
  }};
</script></body></html>"""


# Evaluated in the live WebView when heartbeats arrive: proves the React
# tree actually rendered something, not just that JS ran on a blank page.
_DOM_READY_JS = """(function () {
  var root = document.getElementById('root');
  if (!root) return false;
  var text = (root.innerText || root.textContent || '').replace(/\\s+/g, '');
  if (text.length > 0) return true;
  return root.querySelectorAll('canvas,svg,img,video,button,input,a').length > 0;
})()"""


def _screen_work_area(webview: Any) -> Optional[tuple[int, int, int, int]]:
    """Return the primary screen's usable work area (x, y, width, height).

    Uses pywebview's logical-pixel screen/working-area data, falling back to
    the screen bounds when the frame is unavailable, so callers can keep
    the window inside the taskbar area on small screens.
    """
    try:
        screens = getattr(webview, "screens", None) or []
        if not screens:
            return None
        screen = screens[0]
        sx, sy = int(screen.x), int(screen.y)
        sw, sh = int(screen.width), int(screen.height)
        if sw <= 0 or sh <= 0:
            return None
        frame = getattr(screen, "frame", None)
        if frame is not None:
            fx = int(getattr(frame, "X", getattr(frame, "Left", sx)))
            fy = int(getattr(frame, "Y", getattr(frame, "Top", sy)))
            fw = int(getattr(frame, "Width", sw))
            fh = int(getattr(frame, "Height", sh))
            if 0 < fw <= sw and 0 < fh <= sh:
                return fx, fy, fw, fh
        return sx, sy, sw, sh
    except Exception:
        logger.debug("Screen size unavailable; using default window size", exc_info=True)
        return None


def _window_geometry(webview: Any) -> tuple[int, int, int, int]:
    """Return (width, height, x, y) for the main window.

    Target is 1280x820, centered inside the primary screen's work area and
    clamped so it never overflows the screen or hides under the taskbar.
    All values are pywebview logical pixels.
    """
    width, height = 1280, 820
    area = _screen_work_area(webview)
    if area is None:
        return width, height, 0, 0
    ax, ay, aw, ah = area
    margin = 16
    width = min(width, max(320, aw - margin * 2))
    height = min(height, max(320, ah - margin * 2))
    width = min(width, aw)
    height = min(height, ah)
    x = ax + max(0, (aw - width) // 2)
    y = ay + max(0, (ah - height) // 2)
    return width, height, x, y


def _window_size(webview: Any) -> tuple[int, int]:
    """Backwards-compatible helper returning just (width, height)."""
    width, height, _x, _y = _window_geometry(webview)
    return width, height


def run_app_window(
    url: str,
    app_window: Optional[AppWindow] = None,
    log_path: Optional[Path] = None,
) -> bool:
    """Open DOWNLY in a native app window. Blocks until the window closes.

    Returns True when the native window ran, False when it could not be
    created (missing WebView2 runtime or pywebview unavailable) or when
    the UI never painted and the user chose the browser fallback, so the
    caller can fall back to the system browser with a clear message.
    """
    if os.name == "nt" and not is_webview2_installed():
        logger.warning("Microsoft Edge WebView2 runtime not found")
        wants_download = ask_yes_no(
            APP_NAME,
            "DOWNLY needs the free Microsoft Edge WebView2 runtime to open "
            "in its own app window, and it is not installed on this PC.\n\n"
            "Click Yes to open the free download page, install it, then "
            "start DOWNLY again.\n\n"
            "Click No to use DOWNLY in your web browser this time instead.",
        )
        if wants_download:
            webbrowser.open(WEBVIEW2_DOWNLOAD_URL)
            return True  # User chose to install; do not also open the app.
        return False

    try:
        import webview
    except Exception:
        logger.exception("pywebview is unavailable")
        return False

    # Previous launch never confirmed painting (black window): do not
    # repeat it silently. Offer the browser up front.
    stale_marker = check_and_set_paint_marker()
    logger.info("Paint marker stale=%s", stale_marker)
    if stale_marker:
        wants_browser = ask_yes_no(
            APP_NAME,
            "Downly's app window did not display properly last time "
            "(black window).\n\n"
            "Click Yes to open Downly in your web browser instead "
            "(recommended).\n"
            "Click No to try the app window again.",
        )
        if wants_browser:
            clear_paint_marker()
            return False

    browser_args = build_browser_args(
        os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", ""))
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = browser_args
    logger.info("WebView2 browser arguments: %s", browser_args)

    # Known writable WebView2 user-data folder (pywebview's private-mode
    # default is an uncreated temp path that can collide with leftovers).
    storage_path: Optional[str] = None
    try:
        storage_dir = data_dir() / "webview2"
        storage_dir.mkdir(parents=True, exist_ok=True)
        storage_path = str(storage_dir)
    except OSError:
        logger.warning("Could not create WebView2 storage dir; using default", exc_info=True)
    logger.info(
        "Opening app window url=%s webview2_version=%s storage=%s log=%s",
        url, webview2_version() or "MISSING", storage_path, log_path,
    )

    fallback = {"requested": False}
    try:
        window_api = WindowApi(url=url)
        width, height, x, y = _window_geometry(webview)
        area = _screen_work_area(webview)
        min_size = (
            min(800, area[2]) if area else 800,
            min(560, area[3]) if area else 560,
        )
        window = webview.create_window(
            APP_NAME,
            html=splash_html(log_path),
            width=width,
            height=height,
            x=x,
            y=y,
            min_size=min_size,
            # Match the dark app canvas (--downly-bg) so there is no white
            # flash and a paint failure shows the branded background, never
            # an unexplained grey/white void.
            background_color="#070913",
            text_select=True,
            # Frameless custom window (restored v1.4.0 per owner): no
            # white native title bar; minimize/maximize/close live in the
            # app header (WindowControls) and the header is the drag
            # region. Black-paint protection comes from the branded
            # splash, software-rendering args, paint + DOM watchdog and
            # error dialog -- not from a native frame.
            frameless=True,
            easy_drag=False,
            js_api=window_api,
        )
        window_api._attach(window)
        logger.info("Frameless window created (frameless=True) at t=0")
        _events = getattr(window, "events", None)
        if _events is not None:
            for _name in ("before_show", "shown", "loaded", "closing"):
                try:
                    getattr(_events, _name).__iadd__(
                        (lambda n: lambda *a: logger.info(
                            "Window event %s after %.1fs", n,
                            time.monotonic() - window_api._created_at))(_name)
                    )
                except Exception:
                    logger.debug("Window event %s unavailable", _name, exc_info=True)
        if app_window is not None:
            app_window.attach(window)

        def loader() -> None:
            """Verify the UI is really served, then navigate to it."""
            # Brief splash only: verify + navigate immediately so the
            # Home Page appears without an unnecessary loading screen.
            if not window_api._splash_ready.wait(timeout=0.5):
                logger.info("Splash heartbeat not yet received; verifying frontend anyway")
            ok, detail = False, "not checked"
            for _ in range(20):
                ok, detail = verify_frontend(url)
                if ok:
                    break
                time.sleep(0.5)
            logger.info("Frontend verification ok=%s (%s)", ok, detail)
            try:
                if ok:
                    window.load_url(url)
                else:
                    window.evaluate_js(
                        "window.__downlyError && window.__downlyError("
                        + json.dumps(
                            "DOWNLY's interface could not be loaded from its "
                            f"local server ({detail}). Try Open in browser, "
                            "or quit DOWNLY from the tray and start it again."
                        )
                        + ")"
                    )
            except Exception:
                logger.exception("Could not navigate app window")

        def dom_has_ui() -> bool:
            """Ask the live page whether React actually painted something.

            Heartbeats only prove JS ran; a crashed render still fires them
            and leaves #root empty. Verify real rendered content before
            trusting the window.
            """
            try:
                return bool(window.evaluate_js(_DOM_READY_JS))
            except Exception:
                logger.debug("DOM readiness check failed", exc_info=True)
                return False

        def watchdog() -> None:
            """Never leave the user staring at a black window.

            Purely time-based from window creation: if the splash itself
            does not paint, no JS heartbeat ever starts, so waiting on JS
            would wait forever. 10s without the app heartbeat -> native
            dialog (visible even over a black WebView2 surface); Yes
            closes the window and the caller opens the system browser.
            When heartbeats arrive, also confirm the React root really has
            painted DOM content before clearing the paint marker.
            """
            for attempt in range(2):
                if window_api._app_ready.wait(timeout=10 if attempt == 0 else 20):
                    # JS runs; require a paint (rAF) heartbeat too.
                    if window_api._paint_ready.wait(timeout=5):
                        dom_ok = False
                        for _ in range(6):
                            if dom_has_ui():
                                dom_ok = True
                                break
                            time.sleep(0.5)
                        if dom_ok:
                            # Keep the marker briefly so a crash right after
                            # mount still counts as a failed launch.
                            time.sleep(2)
                            clear_paint_marker()
                            logger.info("Paint + DOM confirmed; marker cleared")
                            return
                        logger.error("App/paint heartbeat arrived but #root has no rendered UI")
                    else:
                        logger.error("App heartbeat without paint heartbeat")
                    # fall through to the dialog below
                else:
                    pass
                if window_api._app_ready.is_set() and window_api._paint_ready.is_set() and dom_has_ui():
                    clear_paint_marker()
                    return
                logger.error(
                    "UI heartbeat timeout attempt=%d splash=%s app=%s paint=%s elapsed=%.1fs",
                    attempt + 1, window_api._splash_ready.is_set(),
                    window_api._app_ready.is_set(), window_api._paint_ready.is_set(),
                    time.monotonic() - window_api._created_at,
                )
                wants_browser = ask_yes_no(
                    APP_NAME,
                    "DOWNLY's app window is not displaying its interface "
                    "(black/blank window).\n\n"
                    "Click Yes to open DOWNLY in your web browser instead.\n"
                    "Click No to keep waiting in the app window."
                    + (f"\n\nLog file:\n{log_path}" if log_path else ""),
                )
                if wants_browser:
                    fallback["requested"] = True
                    try:
                        window.destroy()
                    except Exception:
                        pass
                    return

        threading.Thread(target=loader, name="downly-window-loader", daemon=True).start()
        threading.Thread(target=watchdog, name="downly-window-watchdog", daemon=True).start()

        icon = icon_path()
        start_kwargs: dict[str, Any] = {"private_mode": False}
        if storage_path:
            start_kwargs["storage_path"] = storage_path
        try:
            webview.start(icon=str(icon) if icon else None, **start_kwargs)
        except TypeError:
            try:
                webview.start(**start_kwargs)
            except TypeError:
                webview.start()
    except Exception:
        logger.exception("Native app window failed")
        return False
    if fallback["requested"]:
        logger.warning("User chose browser fallback after black-window watchdog")
        return False
    return True

def start_tray(
    url: str,
    log_path: Path,
    app_window: AppWindow,
    downloads_dir: Optional[Path] = None,
    downloads_resolver: Optional[Callable[[], Path]] = None,
) -> Any:
    """Start the system tray icon in the background; returns the icon or None."""
    import pystray
    from PIL import Image

    icon_file = icon_path()
    image = Image.open(icon_file) if icon_file else Image.new("RGB", (64, 64), "#0B0D12")

    def open_app(icon, item) -> None:  # noqa: ANN001
        if not app_window.show():
            # Window is gone (or never created): reopen it natively.
            threading.Thread(target=run_app_window, args=(url, app_window), daemon=True).start()

    def open_downloads(icon, item) -> None:  # noqa: ANN001
        if downloads_resolver is not None:
            downloads = downloads_resolver()
        else:
            downloads = downloads_dir or (Path.home() / "Downloads" / "DOWNLY")
        downloads.mkdir(parents=True, exist_ok=True)
        os.startfile(str(downloads))  # type: ignore[attr-defined]

    def open_log(icon, item) -> None:  # noqa: ANN001
        os.startfile(str(log_path))  # type: ignore[attr-defined]

    def quit_app(icon, item) -> None:  # noqa: ANN001
        icon.stop()
        app_window.destroy()

    menu = pystray.Menu(
        pystray.MenuItem("Open DOWNLY", open_app, default=True),
        pystray.MenuItem("Open downloads folder", open_downloads),
        pystray.MenuItem("Open log file", open_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit DOWNLY", quit_app),
    )
    tray = pystray.Icon(APP_NAME, image, "DOWNLY - Download your media", menu)
    tray.run_detached()
    return tray


def run_without_window(url: str) -> None:
    """Last-resort fallback: open the browser and block until dismissed."""
    webbrowser.open(url)
    show_message(
        APP_NAME,
        "DOWNLY could not open its app window, so it opened in your web "
        f"browser instead:\n{url}\n\nClick OK to stop DOWNLY.",
    )


def run_self_test_checks(
    settings: Settings, dist_dir: Path, log_path: Path, url: Optional[str] = None
) -> list[str]:
    """Packaged-build diagnostics: version, ffmpeg, ffprobe, node, frontend, log.

    Returns a list of problems (empty = healthy). In a frozen build a
    missing ffmpeg/ffprobe/node is a hard failure: downloads would silently
    lose merging, validation and the YouTube solver.
    """
    import subprocess

    from app.services.ytdlp_engine import resolve_ffmpeg_path, resolve_ffprobe_path, resolve_node_path

    problems: list[str] = []
    frozen = bool(getattr(sys, "frozen", False))
    ffmpeg = resolve_ffmpeg_path(settings)
    ffprobe = resolve_ffprobe_path(settings)
    node = resolve_node_path()
    print(f"DOWNLY v{APP_VERSION} self-test (frozen={frozen})")
    print(f"  log file : {log_path}")
    print(f"  frontend : {dist_dir} ({'ok' if (dist_dir / 'index.html').is_file() else 'MISSING'})")
    if not (dist_dir / "index.html").is_file():
        problems.append("frontend dist missing")
    else:
        assets = sorted((dist_dir / "assets").glob("*")) if (dist_dir / "assets").is_dir() else []
        print(f"  assets   : {len(assets)} file(s) in {dist_dir / 'assets'}")
        if not any(a.suffix == ".js" for a in assets) or not any(a.suffix == ".css" for a in assets):
            problems.append("frontend JS/CSS assets missing")
    if url:
        # The exact check the window loader runs: shell + assets over HTTP.
        ok, detail = verify_frontend(url)
        print(f"  ui http  : {url} -> {'ok' if ok else 'FAILED'} ({detail})")
        if not ok:
            problems.append(f"frontend not served: {detail}")
    for label, path, args in (
        ("ffmpeg", ffmpeg, ["-version"]),
        ("ffprobe", ffprobe, ["-version"]),
        ("node", node, ["--version"]),
    ):
        if not path:
            print(f"  {label:<9}: NOT FOUND")
            if frozen:
                problems.append(f"{label} not found in packaged app")
            continue
        try:
            kwargs: dict[str, Any] = {"capture_output": True, "text": True, "timeout": 30,
                                      "stdin": subprocess.DEVNULL}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run([path, *args], **kwargs)
            first = ((result.stdout or result.stderr or "").strip().splitlines() or [""])[0]
            print(f"  {label:<9}: {path} -> {first[:80]}")
            if result.returncode != 0:
                problems.append(f"{label} exited {result.returncode}")
        except Exception as exc:
            print(f"  {label:<9}: {path} -> FAILED {exc}")
            problems.append(f"{label} could not run: {exc}")
    logger.info(
        "Self-test: version=%s ffmpeg=%s ffprobe=%s node=%s problems=%s",
        APP_VERSION,
        ffmpeg,
        ffprobe,
        node,
        problems,
    )
    return problems


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="DOWNLY", description="DOWNLY desktop application")
    parser.add_argument(
        "--no-window",
        action="store_true",
        help="Run the local server only, without opening the app window (testing/automation).",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Start the local server, verify it answers, then exit.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    _ensure_std_streams()
    log_path = configure_desktop_logging()
    logger.info("Starting %s v%s desktop launcher (frozen=%s)", APP_NAME, APP_VERSION, bool(getattr(sys, "frozen", False)))

    # DOWNLY_NO_BROWSER is the legacy automation flag; it now means
    # "do not open any UI" (the native window replaced the browser).
    no_window = args.no_window or args.self_test or _env_flag("DOWNLY_NO_BROWSER")

    mutex = None
    if not args.self_test:
        mutex = acquire_single_instance()
        if mutex is None:
            logger.info("DOWNLY is already running; focusing the existing instance")
            open_existing_instance(log_path=log_path)
            return 0

    try:
        bin_dir = prepare_runtime_environment()
        dist_dir = frontend_dir()
        port = pick_free_port()
        url = f"http://{HOST}:{port}"
        settings = build_desktop_settings(port, bin_dir)
        from app.services.ytdlp_engine import resolve_ffmpeg_path, resolve_ffprobe_path, resolve_node_path

        logger.info(
            "ffmpeg=%s ffprobe=%s node=%s bin_dir=%s",
            resolve_ffmpeg_path(settings),
            resolve_ffprobe_path(settings),
            resolve_node_path(),
            bin_dir,
        )
        logger.info(
            "frontend_dir=%s index_exists=%s webview2_installed=%s log=%s",
            dist_dir, (dist_dir / "index.html").is_file(), is_webview2_installed(), log_path,
        )
        app = create_desktop_app(settings, dist_dir)

        server, thread = start_server(app, port)
        if not wait_until_ready(url):
            logger.error("DOWNLY server did not become ready; see %s", log_path)
            show_message(
                APP_NAME,
                f"DOWNLY could not start.\n\nSee the log for details:\n{log_path}",
                error=True,
            )
            server.should_exit = True
            thread.join(timeout=10)
            return 1

        write_runtime_file(port, url)
        logger.info("DOWNLY ready at %s", url)
        tray = None
        try:
            if args.self_test:
                problems = run_self_test_checks(settings, dist_dir, log_path, url=url)
                if problems:
                    logger.error("Self-test FAILED: %s", problems)
                    print(f"DOWNLY self-test FAILED: {'; '.join(problems)}")
                    server.should_exit = True
                    thread.join(timeout=10)
                    remove_runtime_file()
                    return 1
                logger.info("Self-test passed: %s answered", url)
                print(f"DOWNLY self-test OK ({url})")
            elif no_window:
                logger.info("Window disabled; waiting for the server to exit")
                while thread.is_alive():
                    thread.join(timeout=0.5)
            else:
                app_window = AppWindow()
                if not _env_flag("DOWNLY_NO_TRAY"):
                    try:
                        tray = start_tray(
                            url,
                            log_path,
                            app_window,
                            settings.downloads_directory,
                            downloads_resolver=lambda: downloads_directory(settings),
                        )
                    except Exception:
                        logger.exception("System tray unavailable; continuing without it")
                if not run_app_window(url, app_window, log_path=log_path):
                    logger.warning("Falling back to the system browser")
                    run_without_window(url)
        finally:
            logger.info("Shutting down DOWNLY")
            if tray is not None:
                try:
                    tray.stop()
                except Exception:
                    pass
            server.should_exit = True
            thread.join(timeout=20)
            remove_runtime_file()
        return 0
    except Exception:
        logger.exception("Fatal error while starting DOWNLY")
        show_message(
            APP_NAME,
            f"DOWNLY crashed while starting.\n\nSee the log for details:\n{log_path}",
            error=True,
        )
        return 1
    finally:
        # Keep the mutex handle alive for the process lifetime; closing is best-effort.
        if mutex and os.name == "nt":
            try:
                ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(mutex))
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
