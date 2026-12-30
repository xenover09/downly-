"""Per-user paths used by the native messaging host.

All locations are derived from LOCALAPPDATA at runtime so the host works for
any Windows user and never depends on a development checkout path.
"""

from __future__ import annotations

import os
from pathlib import Path

from .constants import APP_NAME


def local_app_data() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base)
    return Path.home() / "AppData" / "Local"


def data_dir() -> Path:
    """Matches backend.app.desktop.data_dir(): %LOCALAPPDATA%\\Downly."""
    return local_app_data() / APP_NAME


def runtime_file() -> Path:
    return data_dir() / "runtime.json"


def native_host_dir() -> Path:
    return data_dir() / "native-host"


def host_config_file() -> Path:
    return native_host_dir() / "host-config.json"


def downloads_state_file() -> Path:
    return native_host_dir() / "downloads.json"


def downloads_lock_file() -> Path:
    return native_host_dir() / "downloads.lock"


def manifest_dir() -> Path:
    return data_dir() / "NativeMessaging"


def logs_dir() -> Path:
    return data_dir() / "logs"


def log_file() -> Path:
    return logs_dir() / "native-host.log"
