"""Tiny size-capped log file for the native messaging host.

stdout is reserved for the native messaging protocol, so diagnostics go to
%LOCALAPPDATA%\\Downly\\logs\\native-host.log. Callers must never log tokens or
full source URLs.
"""

from __future__ import annotations

import time
from pathlib import Path

from . import paths

_MAX_LOG_BYTES = 1024 * 1024


def log_event(message: str) -> None:
    try:
        target = paths.log_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if target.stat().st_size > _MAX_LOG_BYTES:
                rotated = target.with_name(target.name + ".old")
                if rotated.exists():
                    rotated.unlink()
                target.replace(rotated)
        except OSError:
            pass
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        safe = " ".join(str(message).split())[:1000]
        with target.open("a", encoding="utf-8") as fh:
            fh.write(f"{stamp} {safe}\n")
    except OSError:
        pass
