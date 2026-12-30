#!/usr/bin/env python3
"""Validate and package the DOWNLY browser extension for Chrome / Edge.

The source tree under browser-extension/ contains tests and developer tools
that must not be shipped in the store archive. This script validates the MV3
manifest, copies only the production files into a clean unpacked directory
(ready for "Load unpacked"), and writes a deterministic Web Store-ready zip.

Usage (from anywhere):
    python browser-extension/tools/package_extension.py
    python browser-extension/tools/package_extension.py --out-dir release

Outputs (default under <repo>/release/):
    downly-extension-1.0.0.zip        Web Store / Enterprise upload archive
    downly-extension-1.0.0-unpacked/  clean unpacked build for testing
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

EXT_ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_ENTRIES = [
    "manifest.json",
    "background",
    "content",
    "popup",
    "settings",
    "shared",
    "icons",
]
REQUIRED_PERMISSIONS = {"nativeMessaging", "storage", "activeTab"}
ALLOWED_PERMISSIONS = REQUIRED_PERMISSIONS
IGNORED_NAMES = {".DS_Store", "Thumbs.db"}
INLINE_SCRIPT_RE = re.compile(r"<script\b(?![^>]*\bsrc\s*=)[^>]*>", re.IGNORECASE)
REMOTE_SCRIPT_RE = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"'](?:https?:)?//", re.IGNORECASE)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def fail(message: str) -> "None":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def validate_manifest(manifest: dict) -> str:
    if manifest.get("manifest_version") != 3:
        fail("manifest_version must be 3 (Manifest V3).")
    version = manifest.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"\d+(\.\d+){0,3}", version):
        fail(f"Invalid manifest version: {version!r}")
    if not manifest.get("name") or not manifest.get("description"):
        fail("manifest name and description are required.")
    if not manifest.get("key"):
        fail("manifest key is required so the extension ID stays stable across installs.")

    permissions = set(manifest.get("permissions") or [])
    missing = REQUIRED_PERMISSIONS - permissions
    if missing:
        fail(f"manifest is missing required permissions: {sorted(missing)}")
    extra = permissions - ALLOWED_PERMISSIONS
    if extra:
        fail(f"manifest requests unexpected permissions: {sorted(extra)}")
    for forbidden in ("host_permissions", "optional_permissions", "webRequest", "cookies", "history", "tabs"):
        if forbidden in manifest or forbidden in permissions:
            fail(f"manifest must not request {forbidden!r}.")

    referenced: list[str] = []

    def check_path(value: str, label: str) -> None:
        if not isinstance(value, str) or not value:
            fail(f"Invalid path for {label}: {value!r}")
        if value.startswith(("http://", "https://", "//", "/")) or ".." in Path(value).parts:
            fail(f"Unsafe or remote path for {label}: {value!r}")
        if not (EXT_ROOT / value).is_file():
            fail(f"Missing file referenced by {label}: {value}")
        referenced.append(value)

    bg = manifest.get("background") or {}
    check_path(bg.get("service_worker"), "background.service_worker")
    action = manifest.get("action") or {}
    check_path(action.get("default_popup"), "action.default_popup")
    for _size, path in (action.get("default_icon") or {}).items():
        check_path(path, "action.default_icon")
    options = manifest.get("options_ui") or {}
    check_path(options.get("page"), "options_ui.page")
    for _size, path in (manifest.get("icons") or {}).items():
        check_path(path, "icons")
    scripts = manifest.get("content_scripts") or []
    if not scripts:
        fail("manifest must declare content_scripts.")
    for entry in scripts:
        if entry.get("matches") and any("http://" in m or "<all_urls>" in m for m in entry["matches"]):
            fail("content scripts must be limited to the HTTPS allowlist, not all URLs.")
        for path in entry.get("js") or []:
            check_path(path, "content_scripts.js")
    for resource in manifest.get("web_accessible_resources") or []:
        for path in resource.get("resources") or []:
            if "*" in path:
                fail(f"web_accessible_resources must be explicit files, got {path!r}")
            check_path(path, "web_accessible_resources")

    # Catch inline scripts or remote script tags in every shipped HTML page.
    for html in EXT_ROOT.rglob("*.html"):
        if any(part in ("tests", "tools") for part in html.parts):
            continue
        text = html.read_text(encoding="utf-8")
        if INLINE_SCRIPT_RE.search(text):
            fail(f"Inline <script> found in {html.relative_to(EXT_ROOT)} (blocked by MV3 CSP).")
        if REMOTE_SCRIPT_RE.search(text):
            fail(f"Remote <script src> found in {html.relative_to(EXT_ROOT)}.")
    return version


def collect_files() -> list[Path]:
    files: list[Path] = []
    for entry in PRODUCTION_ENTRIES:
        target = EXT_ROOT / entry
        if target.is_file():
            files.append(target)
        elif target.is_dir():
            for path in sorted(target.rglob("*")):
                if path.is_file() and path.name not in IGNORED_NAMES:
                    files.append(path)
        else:
            fail(f"Required production entry missing: {entry}")
    seen: set[str] = set()
    for path in files:
        rel = path.relative_to(EXT_ROOT).as_posix()
        if rel in seen:
            fail(f"Duplicate production file: {rel}")
        seen.add(rel)
    return sorted(files, key=lambda p: p.relative_to(EXT_ROOT).as_posix())


def build(out_dir: Path) -> tuple[Path, Path, int]:
    manifest_path = EXT_ROOT / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"manifest.json is not valid JSON: {exc}")
    version = validate_manifest(manifest)
    files = collect_files()

    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"downly-extension-{version}.zip"
    unpacked = out_dir / f"downly-extension-{version}-unpacked"
    if unpacked.exists():
        shutil.rmtree(unpacked)
    unpacked.mkdir(parents=True)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            rel = path.relative_to(EXT_ROOT).as_posix()
            dest = unpacked / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
            info = zipfile.ZipInfo(rel, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compresslevel=9)

    # Verify the archive is complete and free of test/tool files.
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
        if "manifest.json" not in names:
            fail("Packaged zip is missing manifest.json.")
        for rel in names:
            if rel.startswith(("tests/", "tools/")) or rel.endswith(".py"):
                fail(f"Packaged zip unexpectedly contains developer file: {rel}")
        expected = {p.relative_to(EXT_ROOT).as_posix() for p in files}
        if names != expected:
            fail("Packaged zip contents do not match the validated production file list.")
        bad = archive.testzip()
        if bad:
            fail(f"Corrupt entry in zip: {bad}")

    return zip_path, unpacked, len(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and package the DOWNLY browser extension.")
    parser.add_argument(
        "--out-dir",
        default=str(EXT_ROOT.parent / "release"),
        help="Output directory (default: <repo>/release)",
    )
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir).resolve()
    zip_path, unpacked, count = build(out_dir)
    print(f"Validated manifest v{json.loads((EXT_ROOT / 'manifest.json').read_text(encoding='utf-8'))['version']}")
    print(f"Packaged {count} files")
    print(f"Web Store zip : {zip_path} ({zip_path.stat().st_size:,} bytes)")
    print(f"Unpacked build: {unpacked}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
