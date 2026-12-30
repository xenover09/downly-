"""Per-user installer for the DOWNLY native messaging host (Windows).

Run this from the DOWNLY installation (the Inno Setup installer calls it
automatically) or manually:

    downly_native_installer.exe install
    downly_native_installer.exe status
    downly_native_installer.exe uninstall

What ``install`` does, without administrator rights:
  1. Validates the bundled downly_native_host.exe and locates DOWNLY.exe.
  2. Writes %LOCALAPPDATA%\\Downly\\NativeMessaging\\com.downly.engine.json
     (and the Firefox manifest) with absolute paths and allowed origins.
  3. Registers the manifest under HKCU NativeMessagingHosts keys for Chrome,
     Chrome for Testing, Chromium, Edge, Brave, Vivaldi and Firefox.
  4. Saves discovery metadata in %LOCALAPPDATA%\\Downly\\native-host\\
     host-config.json so the host can auto-start the installed DOWNLY.exe.

``uninstall`` removes the registry entries, manifests and native-host state
(it never touches downloaded media files or the DOWNLY library folder).

This file is stdlib-only so it can be frozen with PyInstaller into
downly_native_installer.exe and shipped next to the app.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Iterable, Optional, Protocol

_HERE = Path(__file__).resolve().parent
_HOST_DIR = _HERE.parent / "host"
if str(_HOST_DIR) not in sys.path:
    sys.path.insert(0, str(_HOST_DIR))

from downly_host.constants import (  # noqa: E402
    CHROMIUM_REGISTRY_PATHS,
    DEFAULT_EXTENSION_ID,
    DEFAULT_REGISTER_BROWSERS,
    FIREFOX_EXTENSION_ID,
    FIREFOX_REGISTRY_PATH,
    HOST_NAME,
    HOST_VERSION,
)

EXTENSION_ID_RE = re.compile(r"^[a-p]{32}$")
FIREFOX_ID_RE = re.compile(r"^[A-Za-z0-9._@-]{3,80}$")
CHROME_WEB_STORE_URL = "https://chromewebstore.google.com/"
DEFAULT_DESKTOP_RELATIVE = ("Programs", "Downly", "DOWNLY.exe")


class RegistryBackend(Protocol):
    def set_value(self, subkey: str, value: str) -> None: ...
    def get_value(self, subkey: str) -> Optional[str]: ...
    def delete_value(self, subkey: str) -> bool: ...
    def delete_key_if_empty(self, subkey: str) -> bool: ...


class WinRegistryBackend:
    """Real per-user (HKCU) registry access used on Windows."""

    def __init__(self) -> None:
        if os.name != "nt":  # pragma: no cover - Windows target
            raise RuntimeError("Native messaging registration is only supported on Windows.")
        import winreg

        self._winreg = winreg

    def set_value(self, subkey: str, value: str) -> None:
        winreg = self._winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, value)

    def get_value(self, subkey: str) -> Optional[str]:
        winreg = self._winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
                value, _kind = winreg.QueryValueEx(key, "")
                return value if isinstance(value, str) else None
        except OSError:
            return None

    def delete_value(self, subkey: str) -> bool:
        winreg = self._winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, "")
            return True
        except OSError:
            return False

    def delete_key_if_empty(self, subkey: str) -> bool:
        winreg = self._winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
                subkeys, values, _stamp = winreg.QueryInfoKey(key)
                if subkeys == 0 and values == 0:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, subkey)
                    return True
        except OSError:
            return False
        return False


# --------------------------------------------------------------------- paths
def local_app_data() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base)
    return Path.home() / "AppData" / "Local"


def data_dir() -> Path:
    return local_app_data() / "Downly"


def manifest_dir() -> Path:
    return data_dir() / "NativeMessaging"


def chromium_manifest_path() -> Path:
    return manifest_dir() / f"{HOST_NAME}.json"


def firefox_manifest_path() -> Path:
    return manifest_dir() / f"{HOST_NAME}.firefox.json"


def host_config_path() -> Path:
    return data_dir() / "native-host" / "host-config.json"


def downloads_state_path() -> Path:
    return data_dir() / "native-host" / "downloads.json"


def downloads_lock_path() -> Path:
    return data_dir() / "native-host" / "downloads.lock"


def _template_dir() -> Path:
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidate = Path(bundle) / "configuration"
        if candidate.is_dir():
            return candidate
    dev = _HERE.parent / "configuration"
    if dev.is_dir():
        return dev
    # Fallback used only if templates were not bundled.
    return _HERE


def _load_template(name: str, fallback: dict[str, Any]) -> dict[str, Any]:
    target = _template_dir() / name
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else dict(fallback)
    except (OSError, ValueError):
        return dict(fallback)


# ------------------------------------------------------------------ discovery
def _registry_desktop_candidates() -> list[Path]:
    if os.name != "nt":  # pragma: no cover - Windows target
        return []
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return []
    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    candidates: list[Path] = []
    for root, subkey in roots:
        try:
            parent = winreg.OpenKey(root, subkey)
        except OSError:
            continue
        with parent:
            try:
                count = winreg.QueryInfoKey(parent)[0]
            except OSError:
                continue
            for index in range(count):
                try:
                    name = winreg.EnumKey(parent, index)
                    child = winreg.OpenKey(parent, name)
                except OSError:
                    continue
                values: dict[str, str] = {}
                with child:
                    for value_name in ("DisplayName", "InstallLocation", "DisplayIcon", "Inno Setup: App Path"):
                        try:
                            value, _kind = winreg.QueryValueEx(child, value_name)
                            if isinstance(value, str):
                                values[value_name] = value
                        except OSError:
                            pass
                display = values.get("DisplayName", "").lower()
                location = values.get("InstallLocation", "")
                if "downly" not in display and "downly" not in name.lower() and "downly" not in location.lower():
                    continue
                for raw in (location, values.get("Inno Setup: App Path", "")):
                    if raw.strip():
                        candidates.append(Path(raw.strip().strip('"')) / "DOWNLY.exe")
                icon = values.get("DisplayIcon", "")
                if icon:
                    icon_path = icon.split(",")[0].strip().strip('"')
                    if icon_path:
                        candidate = Path(icon_path)
                        candidates.append(candidate if candidate.name.lower() == "downly.exe" else candidate.parent / "DOWNLY.exe")
    return candidates


def _valid_desktop_exe(path: Any) -> Optional[Path]:
    if not path:
        return None
    try:
        candidate = Path(str(path)).expanduser()
        if not candidate.is_absolute() or candidate.name.lower() != "downly.exe" or not candidate.is_file():
            return None
        return candidate.resolve()
    except (OSError, ValueError):
        return None


def find_desktop_exe(explicit: Optional[str] = None) -> Optional[Path]:
    candidates: list[Any] = []
    if explicit:
        candidates.append(explicit)
    env_override = os.environ.get("DOWNLY_EXE_PATH")
    if env_override:
        candidates.append(env_override)
    try:
        existing = json.loads(host_config_path().read_text(encoding="utf-8"))
        if isinstance(existing, dict) and isinstance(existing.get("desktop_exe"), str):
            candidates.append(existing["desktop_exe"])
    except (OSError, ValueError):
        pass
    candidates.append(local_app_data().joinpath(*DEFAULT_DESKTOP_RELATIVE))
    for candidate in candidates:
        resolved = _valid_desktop_exe(candidate)
        if resolved:
            return resolved
    for candidate in _registry_desktop_candidates():
        resolved = _valid_desktop_exe(candidate)
        if resolved:
            return resolved
    # Development checkout convenience (relative to the repo, never an
    # absolute path baked into the installer).
    repo_release = _HERE.parents[1] / "release" / "DOWNLY" / "DOWNLY.exe"
    return _valid_desktop_exe(repo_release)


def find_host_exe(explicit: Optional[str] = None) -> Optional[Path]:
    candidates: list[Any] = []
    if explicit:
        candidates.append(explicit)
    env_override = os.environ.get("DOWNLY_NATIVE_HOST_EXE")
    if env_override:
        candidates.append(env_override)
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "downly_native_host.exe")
    else:
        candidates.append(_HERE.parent / "host" / "dist" / "downly_native_host.exe")
        candidates.append(Path(__file__).resolve().parent / "dist" / "downly_native_host.exe")
    for candidate in candidates:
        try:
            path = Path(str(candidate)).expanduser()
            if path.is_absolute() and path.is_file() and path.suffix.lower() == ".exe":
                return path.resolve()
        except (OSError, ValueError):
            continue
    return None


# ----------------------------------------------------------- extension IDs
def parse_extension_ids(values: Iterable[str]) -> list[str]:
    ids: list[str] = []
    seen: set[str] = set()
    for value in values:
        for piece in str(value).replace(";", ",").split(","):
            candidate = piece.strip()
            if not candidate:
                continue
            if not EXTENSION_ID_RE.match(candidate):
                raise ValueError(
                    f"Invalid Chromium extension ID '{candidate}'. Expected 32 letters in the range a-p."
                )
            if candidate not in seen:
                ids.append(candidate)
                seen.add(candidate)
    return ids


def parse_browser_values(values: Optional[Iterable[str]]) -> list[str]:
    if not values:
        return list(DEFAULT_REGISTER_BROWSERS)
    result: list[str] = []
    valid = set(DEFAULT_REGISTER_BROWSERS)
    for value in values:
        for piece in str(value).split(","):
            name = piece.strip().lower()
            if not name:
                continue
            if name == "all":
                name = "*"
            if name != "*" and name not in valid:
                raise ValueError(
                    f"Unknown browser '{name}'. Valid names: {', '.join(sorted(valid))}, all."
                )
            if name == "*":
                for item in DEFAULT_REGISTER_BROWSERS:
                    if item not in result:
                        result.append(item)
            elif name not in result:
                result.append(name)
    if not result:
        raise ValueError("At least one browser must be selected.")
    return result


# ------------------------------------------------------------- file helpers
def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# -------------------------------------------------------------------- actions
def install(
    registry: RegistryBackend,
    *,
    host_exe: Optional[Path],
    desktop_exe: Optional[Path],
    extension_ids: Iterable[str] = (),
    browsers: Optional[Iterable[str]] = None,
    firefox_extension_id: str = FIREFOX_EXTENSION_ID,
) -> dict[str, Any]:
    if host_exe is None or not host_exe.is_file():
        raise ValueError(
            "downly_native_host.exe was not found. Build it or pass --host-exe PATH."
        )
    if host_exe.suffix.lower() != ".exe":
        raise ValueError("The native host must be a Windows .exe file.")
    if not FIREFOX_ID_RE.match(firefox_extension_id):
        raise ValueError("Invalid Firefox extension ID.")
    extras = parse_extension_ids(extension_ids)
    existing_config = _read_json(host_config_path())
    existing_ids = existing_config.get("extension_ids") if isinstance(existing_config.get("extension_ids"), list) else []
    ordered_ids: list[str] = []
    for candidate in [DEFAULT_EXTENSION_ID, *extras, *[str(x) for x in existing_ids]]:
        if EXTENSION_ID_RE.match(candidate) and candidate not in ordered_ids:
            ordered_ids.append(candidate)
    browser_list = parse_browser_values(browsers)

    manifest_dir().mkdir(parents=True, exist_ok=True)
    origins = [f"chrome-extension://{ext_id}/" for ext_id in ordered_ids]
    chromium_manifest = _load_template(
        "manifest.chromium.template.json",
        {"name": HOST_NAME, "description": "DOWNLY Native Messaging Host", "type": "stdio"},
    )
    chromium_manifest.update(
        {
            "name": HOST_NAME,
            "path": str(host_exe),
            "type": "stdio",
            "allowed_origins": origins,
        }
    )
    chromium_path = chromium_manifest_path()
    _atomic_write_json(chromium_path, chromium_manifest)

    firefox_path: Optional[Path] = None
    if "firefox" in browser_list:
        firefox_manifest = _load_template(
            "manifest.firefox.template.json",
            {"name": HOST_NAME, "description": "DOWNLY Native Messaging Host", "type": "stdio"},
        )
        firefox_manifest.update(
            {
                "name": HOST_NAME,
                "path": str(host_exe),
                "type": "stdio",
                "allowed_extensions": [firefox_extension_id],
            }
        )
        firefox_path = firefox_manifest_path()
        _atomic_write_json(firefox_path, firefox_manifest)

    registered: list[str] = []
    for browser in browser_list:
        if browser == "firefox":
            if firefox_path is not None:
                registry.set_value(f"{FIREFOX_REGISTRY_PATH}\\{HOST_NAME}", str(firefox_path))
                registered.append(browser)
            continue
        registry.set_value(f"{CHROMIUM_REGISTRY_PATHS[browser]}\\{HOST_NAME}", str(chromium_path))
        registered.append(browser)

    config = {
        "host_name": HOST_NAME,
        "host_version": HOST_VERSION,
        "host_exe": str(host_exe),
        "desktop_exe": str(desktop_exe) if desktop_exe else None,
        "extension_ids": ordered_ids,
        "firefox_extension_id": firefox_extension_id,
        "browsers": browser_list,
        "manifest": str(chromium_path),
        "firefox_manifest": str(firefox_path) if firefox_path else None,
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _atomic_write_json(host_config_path(), config)
    return {
        "host_name": HOST_NAME,
        "host_version": HOST_VERSION,
        "host_exe": str(host_exe),
        "desktop_exe": str(desktop_exe) if desktop_exe else None,
        "chrome_extension_id": ordered_ids[0],
        "chrome_extension_ids": ordered_ids,
        "firefox_extension_id": firefox_extension_id,
        "manifest": str(chromium_path),
        "registered_browsers": registered,
        "desktop_found": desktop_exe is not None,
    }


def uninstall(
    registry: RegistryBackend,
    *,
    browsers: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Remove registry entries and local host metadata.

    When ``browsers`` is omitted every supported browser key is removed, even
    if the previous install only selected a subset, so stale registrations
    from older builds are cleaned up too.
    """
    browser_list = parse_browser_values(browsers)
    full_uninstall = browsers is None
    removed_registry: list[str] = []
    missing_registry: list[str] = []
    for browser in browser_list:
        rel = FIREFOX_REGISTRY_PATH if browser == "firefox" else CHROMIUM_REGISTRY_PATHS[browser]
        key = f"{rel}\\{HOST_NAME}"
        if registry.delete_value(key):
            removed_registry.append(browser)
        else:
            missing_registry.append(browser)
        registry.delete_key_if_empty(key)

    removed_files: list[str] = []
    files_to_remove: list[Path] = []
    if full_uninstall:
        files_to_remove = [
            chromium_manifest_path(),
            firefox_manifest_path(),
            host_config_path(),
            downloads_state_path(),
            downloads_lock_path(),
        ]
    elif "firefox" in browser_list:
        # Only Firefox uses this manifest; Chromium browsers share the other one.
        files_to_remove = [firefox_manifest_path()]
    for path in files_to_remove:
        try:
            if path.exists():
                path.unlink()
                removed_files.append(path.name)
        except OSError:
            pass
    # Remove now-empty metadata directories, but keep logs and any saved media.
    if full_uninstall:
        for folder in (manifest_dir(), host_config_path().parent):
            try:
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            except OSError:
                pass
    return {
        "removed_registry": removed_registry,
        "missing_registry": missing_registry,
        "removed_files": removed_files,
    }


def status(registry: RegistryBackend) -> dict[str, Any]:
    config = _read_json(host_config_path())
    registry_state: dict[str, Optional[str]] = {}
    for browser in DEFAULT_REGISTER_BROWSERS:
        rel = FIREFOX_REGISTRY_PATH if browser == "firefox" else CHROMIUM_REGISTRY_PATHS[browser]
        registry_state[browser] = registry.get_value(f"{rel}\\{HOST_NAME}")
    chromium_path = chromium_manifest_path()
    chromium_manifest = _read_json(chromium_path) if chromium_path.exists() else {}
    host_path = config.get("host_exe") if isinstance(config, dict) else None
    host_ok = isinstance(host_path, str) and Path(host_path).is_file()
    desktop_path = config.get("desktop_exe") if isinstance(config, dict) else None
    desktop_ok = isinstance(desktop_path, str) and Path(desktop_path).is_file()
    return {
        "host_name": HOST_NAME,
        "host_version": HOST_VERSION,
        "config": config,
        "manifest": str(chromium_path) if chromium_path.exists() else None,
        "manifest_valid": (
            chromium_manifest.get("name") == HOST_NAME
            and chromium_manifest.get("path") == host_path
            and chromium_manifest.get("type") == "stdio"
            and bool(chromium_manifest.get("allowed_origins"))
        ),
        "host_exe_present": host_ok,
        "desktop_exe_present": desktop_ok,
        "registry": registry_state,
        "registered_browsers": [name for name, value in registry_state.items() if value == str(chromium_path) or (name == "firefox" and value == str(firefox_manifest_path()) and value)],
        "installed": bool(config) and host_ok,
    }


# ----------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="downly_native_installer",
        description="Register or remove the DOWNLY browser extension's native messaging host.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument(
            "--browsers",
            action="append",
            help="Comma-separated browsers: chrome,chrome_for_testing,chromium,edge,brave,vivaldi,firefox,all",
        )

    p_install = sub.add_parser("install", help="Register the native messaging host for the current user")
    p_install.add_argument("--host-exe", help="Path to downly_native_host.exe (auto-detected next to this installer)")
    p_install.add_argument("--desktop-exe", help="Path to DOWNLY.exe (auto-detected when omitted)")
    p_install.add_argument(
        "--extension-id",
        action="append",
        default=[],
        help="Extra Chromium extension ID (for example a Chrome Web Store item ID); may be repeated",
    )
    p_install.add_argument("--firefox-extension-id", default=FIREFOX_EXTENSION_ID)
    add_common(p_install)

    p_uninstall = sub.add_parser("uninstall", help="Remove native messaging registrations for the current user")
    add_common(p_uninstall)

    p_status = sub.add_parser("status", help="Show registration status")
    p_status.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    return parser


def _print_human(command: str, result: dict[str, Any]) -> None:
    if command == "install":
        print(f"DOWNLY native host {result['host_version']} registered ({HOST_NAME}).")
        print(f"  Host:      {result['host_exe']}")
        print(f"  DOWNLY:    {result['desktop_exe'] or 'not detected (the host will search on demand)'}")
        print(f"  Manifest:  {result['manifest']}")
        print(f"  Chrome extension ID: {result['chrome_extension_id']}")
        print(f"  Browsers:  {', '.join(result['registered_browsers']) or 'none'}")
        if not result.get("desktop_found"):
            print("  Note: DOWNLY.exe was not found yet. Install/open DOWNLY once, then re-run install if needed.")
    elif command == "uninstall":
        print(f"DOWNLY native host {HOST_NAME} unregistered.")
        print(f"  Registry entries removed: {', '.join(result['removed_registry']) or 'none'}")
        print(f"  Metadata files removed:   {', '.join(result['removed_files']) or 'none'}")
    elif command == "status":
        print(f"Host: {result['host_name']} {result['host_version']}")
        print(f"Installed: {'yes' if result['installed'] else 'no'}")
        print(f"Manifest valid: {'yes' if result['manifest_valid'] else 'no'}")
        print(f"Host executable present: {'yes' if result['host_exe_present'] else 'no'}")
        print(f"DOWNLY executable present: {'yes' if result['desktop_exe_present'] else 'no'}")
        print(f"Registered browsers: {', '.join(result['registered_browsers']) or 'none'}")
        for name, value in result["registry"].items():
            if value:
                print(f"  {name}: {value}")


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        registry = WinRegistryBackend()
        if args.command == "install":
            host_exe = find_host_exe(args.host_exe)
            desktop_exe = find_desktop_exe(args.desktop_exe)
            result = install(
                registry,
                host_exe=host_exe,
                desktop_exe=desktop_exe,
                extension_ids=args.extension_id,
                browsers=args.browsers,
                firefox_extension_id=args.firefox_extension_id,
            )
            _print_human("install", result)
            return 0
        if args.command == "uninstall":
            result = uninstall(registry, browsers=args.browsers)
            _print_human("uninstall", result)
            return 0
        result = status(registry)
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            _print_human("status", result)
        return 0 if result["installed"] else 1
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"downly_native_installer: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
