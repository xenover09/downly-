"""Windows desktop launcher for DOWNLY.

Runs the FastAPI backend and the pre-built React frontend from a single local
process, binds to loopback only, and wires up the bundled FFmpeg/Node.js
runtimes. Intended to be packaged with PyInstaller; also works from a source
checkout for development/testing.
"""

from __future__ import annotations

import ctypes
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

APP_NAME = "DOWNLY"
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


def open_existing_instance(timeout: float = 12.0) -> None:
    """Open the already-running instance, waiting briefly if it is still booting."""
    deadline = time.monotonic() + timeout
    url = ""
    while time.monotonic() < deadline:
        try:
            info = json.loads(runtime_file().read_text(encoding="utf-8"))
            url = str(info.get("url") or "")
        except (OSError, ValueError, TypeError):
            url = ""
        if url.startswith(f"http://{HOST}:"):
            break
        time.sleep(0.25)
    if url.startswith(f"http://{HOST}:"):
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
    }
    ffmpeg = bin_dir / "ffmpeg.exe"
    if ffmpeg.is_file():
        overrides["ffmpeg_location"] = str(ffmpeg)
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


def run_tray(
    url: str,
    log_path: Path,
    downloads_dir: Optional[Path] = None,
    downloads_resolver: Optional[Callable[[], Path]] = None,
) -> None:
    """Run the system tray icon (blocks until the user quits)."""
    import pystray
    from PIL import Image

    icon_file = icon_path()
    image = Image.open(icon_file) if icon_file else Image.new("RGB", (64, 64), "#0B0D12")

    def open_app(icon, item) -> None:  # noqa: ANN001
        webbrowser.open(url)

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

    menu = pystray.Menu(
        pystray.MenuItem("Open DOWNLY", open_app, default=True),
        pystray.MenuItem("Open downloads folder", open_downloads),
        pystray.MenuItem("Open log file", open_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit DOWNLY", quit_app),
    )
    tray = pystray.Icon(APP_NAME, image, "DOWNLY - Download your media", menu)
    tray.run()


def run_without_tray(url: str) -> None:
    """Fallback when pystray is unavailable: block until the user dismisses."""
    show_message(
        APP_NAME,
        f"DOWNLY is running at:\n{url}\n\nClick OK to stop DOWNLY.",
    )


def main() -> int:
    _ensure_std_streams()
    log_path = configure_desktop_logging()
    logger.info("Starting %s desktop launcher", APP_NAME)

    mutex = acquire_single_instance()
    if mutex is None:
        logger.info("DOWNLY is already running; opening the existing instance")
        open_existing_instance()
        return 0

    try:
        bin_dir = prepare_runtime_environment()
        dist_dir = frontend_dir()
        port = pick_free_port()
        url = f"http://{HOST}:{port}"
        settings = build_desktop_settings(port, bin_dir)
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
        try:
            if not _env_flag("DOWNLY_NO_BROWSER"):
                webbrowser.open(url)

            if _env_flag("DOWNLY_NO_TRAY"):
                logger.info("Tray disabled (DOWNLY_NO_TRAY); waiting for the server to exit")
                while thread.is_alive():
                    thread.join(timeout=0.5)
            else:
                try:
                    run_tray(
                        url,
                        log_path,
                        settings.downloads_directory,
                        downloads_resolver=lambda: downloads_directory(settings),
                    )
                except Exception:
                    logger.exception("System tray unavailable; using fallback dialog")
                    run_without_tray(url)
        finally:
            logger.info("Shutting down DOWNLY")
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
