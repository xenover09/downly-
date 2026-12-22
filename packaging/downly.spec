# -*- mode: python ; coding: utf-8 -*-
r"""PyInstaller specification for the DOWNLY Windows desktop application.

Build from the repository root (or use build_windows_exe.ps1):

    backend\.venv\Scripts\pyinstaller.exe --noconfirm --clean ^
        --distpath release --workpath build\pyinstaller packaging\downly.spec

Set DOWNLY_ONEFILE=1 to produce a single-file executable instead of the
recommended one-directory distribution.
"""

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
BACKEND = ROOT / "backend"
VENDOR_BIN = ROOT / "vendor" / "bin"
FRONTEND_DIST = ROOT / "frontend" / "dist"
ICON = ROOT / "vendor" / "downly.ico"
VERSION_INFO = ROOT / "packaging" / "version_info.txt"

missing = [
    str(path)
    for path in (
        FRONTEND_DIST / "index.html",
        VENDOR_BIN / "ffmpeg.exe",
        # ffprobe.exe is required for strict container/codec validation of
        # every delivered MP4/MP3 and for the packaged --self-test.
        VENDOR_BIN / "ffprobe.exe",
        # node.exe stays: yt-dlp's YouTube JS challenge solver needs it.
        VENDOR_BIN / "node.exe",
    )
    if not path.is_file()
]
if missing:
    raise SystemExit(
        "Missing build inputs:\n  "
        + "\n  ".join(missing)
        + "\nRun build_windows_exe.ps1 to build/download them automatically."
    )

datas = [
    (str(FRONTEND_DIST), "frontend_dist"),
    (str(VENDOR_BIN / "ffmpeg.exe"), "bin"),
    (str(VENDOR_BIN / "ffprobe.exe"), "bin"),
    (str(VENDOR_BIN / "node.exe"), "bin"),
]
# yt-dlp-ejs ships JavaScript solver payloads loaded as package data.
datas += collect_data_files("yt_dlp_ejs", includes=["**/*.js"])
# pywebview ships platform backends and .NET interop payloads that
# PyInstaller cannot discover statically.
_webview_datas, _webview_binaries, _webview_hidden = collect_all("webview")
datas += _webview_datas
if ICON.is_file():
    datas.append((str(ICON), "."))

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "pystray._win32",
    # Native app window (pywebview -> Edge WebView2 on Windows).
    "webview",
    "webview.platforms.edgechromium",
    "clr",
    "pythonnet",
    "yt_dlp_ejs.yt.solver",
]
# yt-dlp's lazy extractors load the real extractor modules dynamically
# (importlib.import_module), which PyInstaller cannot discover statically.
hiddenimports += collect_submodules("yt_dlp.extractor")
hiddenimports += _webview_hidden

a = Analysis(
    [str(BACKEND / "downly_desktop.py")],
    pathex=[str(BACKEND)],
    binaries=_webview_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "pytest_asyncio"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe_kwargs = dict(
    name="DOWNLY",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON) if ICON.is_file() else None,
)
if VERSION_INFO.is_file():
    exe_kwargs["version"] = str(VERSION_INFO)

if os.environ.get("DOWNLY_ONEFILE") == "1":
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        **exe_kwargs,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        **exe_kwargs,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="DOWNLY",
    )
