"""Generate the DOWNLY browser extension icons from the original logo.

Usage (from the repository root):
    backend\\.venv\\Scripts\\python.exe browser-extension\\tools\\generate_icons.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "frontend" / "public" / "downly-logo.png"
OUT_DIR = ROOT / "browser-extension" / "icons"
SIZES = (16, 32, 48, 128)


def main() -> int:
    try:
        from PIL import Image
    except ImportError:
        print("Pillow is required to generate icons (pip install pillow).", file=sys.stderr)
        return 1
    if not SOURCE.is_file():
        print(f"Logo not found: {SOURCE}", file=sys.stderr)
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    source = Image.open(SOURCE).convert("RGBA")
    for size in SIZES:
        # Two-step downscale keeps the thin neon lines readable at small sizes.
        working = source
        while working.width > size * 2:
            working = working.resize((working.width // 2, working.height // 2), Image.Resampling.LANCZOS)
        resized = working.resize((size, size), Image.Resampling.LANCZOS)
        target = OUT_DIR / f"icon-{size}.png"
        resized.save(target, format="PNG", optimize=True)
        print(f"Wrote {target.relative_to(ROOT)} ({size}x{size})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
