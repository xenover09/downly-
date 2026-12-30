# -*- mode: python ; coding: utf-8 -*-
r"""PyInstaller spec for downly_native_host.exe (one-file, console).

Build from the repository root via native-messaging\build_native.ps1, or:

    backend\.venv\Scripts\pyinstaller.exe --noconfirm --clean ^
        --distpath native-messaging\dist --workpath build\native-messaging ^
        native-messaging\host\downly_native_host.spec

The host is stdlib-only and talks Chrome native messaging over stdin/stdout,
so it must stay a console executable. One-file keeps the manifest pointing at
a single absolute path with no side-by-side runtime directory to manage.
"""

from pathlib import Path

HOST_DIR = Path(SPECPATH).resolve()

a = Analysis(
    [str(HOST_DIR / "run_host.py")],
    pathex=[str(HOST_DIR)],
    binaries=[],
    datas=[],
    hiddenimports=["downly_host.main"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PIL", "pytest", "pytest_asyncio", "numpy", "setuptools", "pip"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="downly_native_host",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
