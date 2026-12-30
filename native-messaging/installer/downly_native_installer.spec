# -*- mode: python ; coding: utf-8 -*-
r"""PyInstaller spec for downly_native_installer.exe (one-file, console).

The installer is stdlib-only, bundles the native messaging manifest templates
under the ``configuration`` data folder and is shipped next to
downly_native_host.exe in ``{app}\native``. Inno Setup runs it after install
and before uninstall.
"""

from pathlib import Path

INSTALLER_DIR = Path(SPECPATH).resolve()
ROOT = INSTALLER_DIR.parent
HOST_DIR = ROOT / "host"
CONFIG_DIR = ROOT / "configuration"

a = Analysis(
    [str(INSTALLER_DIR / "install_native_host.py")],
    pathex=[str(INSTALLER_DIR), str(HOST_DIR)],
    binaries=[],
    datas=[(str(CONFIG_DIR), "configuration")],
    hiddenimports=["downly_host.constants"],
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
    name="downly_native_installer",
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
