"""Shared pytest configuration for native messaging host/installer tests."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST_DIR = ROOT / "host"
INSTALLER_DIR = ROOT / "installer"

for folder in (HOST_DIR, INSTALLER_DIR):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
