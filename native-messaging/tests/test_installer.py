"""Tests for the per-user native messaging installer (registration + removal)."""

from __future__ import annotations

import json
import os
import time

import pytest

import install_native_host as installer
from downly_host.constants import (
    CHROMIUM_REGISTRY_PATHS,
    DEFAULT_EXTENSION_ID,
    DEFAULT_REGISTER_BROWSERS,
    FIREFOX_EXTENSION_ID,
    FIREFOX_REGISTRY_PATH,
    HOST_NAME,
)

EXTRA_ID = "abcdefghijklmnopabcdefghijklmnop"


class FakeRegistry:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.deleted_keys: list[str] = []

    def set_value(self, subkey: str, value: str) -> None:
        self.values[subkey] = value

    def get_value(self, subkey: str):
        return self.values.get(subkey)

    def delete_value(self, subkey: str) -> bool:
        return self.values.pop(subkey, None) is not None

    def delete_key_if_empty(self, subkey: str) -> bool:
        # Simulate a registry key that only contains the host value: removing
        # the value also removes the key.
        if subkey not in self.values:
            self.deleted_keys.append(subkey)
            return True
        return False


@pytest.fixture()
def env(tmp_path, monkeypatch):
    local = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.delenv("DOWNLY_EXE_PATH", raising=False)
    monkeypatch.delenv("DOWNLY_NATIVE_HOST_EXE", raising=False)

    host_exe = tmp_path / "Downly" / "native" / "downly_native_host.exe"
    host_exe.parent.mkdir(parents=True)
    host_exe.write_bytes(b"MZ host")
    desktop_exe = tmp_path / "Programs" / "Downly" / "DOWNLY.exe"
    desktop_exe.parent.mkdir(parents=True)
    desktop_exe.write_bytes(b"MZ desktop")

    registry = FakeRegistry()
    return {
        "tmp": tmp_path,
        "local": local,
        "host_exe": host_exe.resolve(),
        "desktop_exe": desktop_exe,
        "registry": registry,
        "manifest": local / "Downly" / "NativeMessaging" / f"{HOST_NAME}.json",
        "firefox_manifest": local / "Downly" / "NativeMessaging" / f"{HOST_NAME}.firefox.json",
        "config": local / "Downly" / "native-host" / "host-config.json",
    }


def install_default(env, **overrides):
    kwargs = {
        "host_exe": env["host_exe"],
        "desktop_exe": env["desktop_exe"],
    }
    kwargs.update(overrides)
    return installer.install(env["registry"], **kwargs)


# ------------------------------------------------------------------- parsers
def test_parse_extension_ids_trims_splits_and_dedupes():
    assert installer.parse_extension_ids(["  " + EXTRA_ID + "  "]) == [EXTRA_ID]
    assert installer.parse_extension_ids([f"{EXTRA_ID},{DEFAULT_EXTENSION_ID};{EXTRA_ID}"]) == [
        EXTRA_ID,
        DEFAULT_EXTENSION_ID,
    ]
    assert installer.parse_extension_ids([]) == []
    assert installer.parse_extension_ids(["", " , "]) == []


@pytest.mark.parametrize(
    "bad",
    [
        "too-short",
        "a" * 31,
        "a" * 33,
        "A" * 32,  # uppercase is not valid in Chromium IDs
        "q" * 32,  # only letters a-p are valid
        "abcdefghijklmnopabcdefghijklmno!",
        "../" + "a" * 29,
    ],
)
def test_parse_extension_ids_rejects_invalid(bad):
    with pytest.raises(ValueError, match="Invalid Chromium extension ID"):
        installer.parse_extension_ids([bad])


def test_parse_browser_values_defaults_and_expansion():
    assert installer.parse_browser_values(None) == list(DEFAULT_REGISTER_BROWSERS)
    assert installer.parse_browser_values([]) == list(DEFAULT_REGISTER_BROWSERS)
    assert installer.parse_browser_values(["all"]) == list(DEFAULT_REGISTER_BROWSERS)
    assert installer.parse_browser_values(["Edge, chrome", "edge"]) == ["edge", "chrome"]
    assert set(installer.parse_browser_values(["firefox", "*"])) == set(DEFAULT_REGISTER_BROWSERS)
    assert len(installer.parse_browser_values(["firefox", "*"])) == len(DEFAULT_REGISTER_BROWSERS)
    with pytest.raises(ValueError, match="At least one browser"):
        installer.parse_browser_values([" , "])
    with pytest.raises(ValueError, match="Unknown browser"):
        installer.parse_browser_values(["netscape"])


# -------------------------------------------------------------------- install
def test_install_registers_all_browsers_and_writes_manifests(env):
    result = install_default(env)
    registry = env["registry"]

    assert result["host_name"] == HOST_NAME
    assert result["host_version"] == "1.0.0"
    assert result["host_exe"] == str(env["host_exe"])
    assert result["chrome_extension_id"] == DEFAULT_EXTENSION_ID
    assert result["registered_browsers"] == list(DEFAULT_REGISTER_BROWSERS)
    assert result["desktop_found"] is True

    chromium = json.loads(env["manifest"].read_text(encoding="utf-8"))
    assert chromium == {
        "name": HOST_NAME,
        "description": "DOWNLY Native Messaging Host",
        "path": str(env["host_exe"]),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{DEFAULT_EXTENSION_ID}/"],
    }
    firefox = json.loads(env["firefox_manifest"].read_text(encoding="utf-8"))
    assert firefox == {
        "name": HOST_NAME,
        "description": "DOWNLY Native Messaging Host",
        "path": str(env["host_exe"]),
        "type": "stdio",
        "allowed_extensions": [FIREFOX_EXTENSION_ID],
    }

    # Every Chromium browser key points at the shared Chromium manifest.
    for browser, rel in CHROMIUM_REGISTRY_PATHS.items():
        assert registry.values[f"{rel}\\{HOST_NAME}"] == str(env["manifest"])
    assert registry.values[f"{FIREFOX_REGISTRY_PATH}\\{HOST_NAME}"] == str(env["firefox_manifest"])

    config = json.loads(env["config"].read_text(encoding="utf-8"))
    assert config["host_name"] == HOST_NAME
    assert config["host_exe"] == str(env["host_exe"])
    assert config["desktop_exe"] == str(env["desktop_exe"])
    assert config["extension_ids"] == [DEFAULT_EXTENSION_ID]
    assert config["firefox_extension_id"] == FIREFOX_EXTENSION_ID
    assert config["browsers"] == list(DEFAULT_REGISTER_BROWSERS)
    # Paths written by the installer must be absolute for the browser.
    assert os.path.isabs(chromium["path"])
    assert not list(env["manifest"].parent.glob("*.tmp"))


def test_install_with_extra_extension_ids_and_subset_of_browsers(env):
    result = install_default(
        env,
        extension_ids=[EXTRA_ID],
        browsers=["edge", "firefox"],
    )
    registry = env["registry"]
    assert result["registered_browsers"] == ["edge", "firefox"]
    assert result["chrome_extension_ids"] == [DEFAULT_EXTENSION_ID, EXTRA_ID]

    chromium = json.loads(env["manifest"].read_text(encoding="utf-8"))
    assert chromium["allowed_origins"] == [
        f"chrome-extension://{DEFAULT_EXTENSION_ID}/",
        f"chrome-extension://{EXTRA_ID}/",
    ]
    assert set(registry.values) == {
        f"{CHROMIUM_REGISTRY_PATHS['edge']}\\{HOST_NAME}",
        f"{FIREFOX_REGISTRY_PATH}\\{HOST_NAME}",
    }
    assert env["firefox_manifest"].exists()

    # A later install without --extension-id keeps previously registered IDs.
    second = install_default(env, browsers=["chrome", "edge"])
    assert second["chrome_extension_ids"] == [DEFAULT_EXTENSION_ID, EXTRA_ID]
    config = json.loads(env["config"].read_text(encoding="utf-8"))
    assert config["extension_ids"] == [DEFAULT_EXTENSION_ID, EXTRA_ID]
    assert config["browsers"] == ["chrome", "edge"]


def test_install_without_firefox_does_not_write_a_firefox_manifest(env):
    result = install_default(env, browsers=["chrome"])
    assert result["registered_browsers"] == ["chrome"]
    assert not env["firefox_manifest"].exists()
    config = json.loads(env["config"].read_text(encoding="utf-8"))
    assert config["firefox_manifest"] is None


def test_install_custom_firefox_id_and_desktop_missing(env):
    result = install_default(
        env,
        desktop_exe=None,
        browsers=["firefox"],
        firefox_extension_id="downly-test@example.org",
    )
    assert result["desktop_found"] is False
    assert result["desktop_exe"] is None
    firefox = json.loads(env["firefox_manifest"].read_text(encoding="utf-8"))
    assert firefox["allowed_extensions"] == ["downly-test@example.org"]

    # A second install without explicit firefox extension id keeps working.
    again = install_default(env, browsers=["firefox"])
    assert again["desktop_found"] is True


def test_install_preserves_template_description_when_customized(env, monkeypatch, tmp_path):
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    (template_dir / "manifest.chromium.template.json").write_text(
        json.dumps({"description": "Custom description"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(installer, "_template_dir", lambda: template_dir)
    install_default(env, browsers=["chrome"])
    chromium = json.loads(env["manifest"].read_text(encoding="utf-8"))
    assert chromium["description"] == "Custom description"
    assert chromium["name"] == HOST_NAME
    assert chromium["allowed_origins"]


@pytest.mark.parametrize("host_kind", ["none", "missing-file", "not-exe"])
def test_install_validates_host_executable(env, tmp_path, host_kind):
    if host_kind == "none":
        host = None
    elif host_kind == "missing-file":
        host = tmp_path / "missing" / "downly_native_host.exe"
    else:
        host = tmp_path / "not-an-exe.txt"
        host.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="downly_native_host.exe|Windows .exe"):
        install_default(env, host_exe=host)
    assert env["registry"].values == {}
    assert not env["manifest"].exists()


def test_install_rejects_invalid_extension_and_firefox_ids(env):
    with pytest.raises(ValueError, match="Invalid Chromium extension ID"):
        install_default(env, extension_ids=["not-an-id"])
    with pytest.raises(ValueError, match="Invalid Firefox extension ID"):
        install_default(env, firefox_extension_id="bad id!")
    assert env["registry"].values == {}
    assert not env["config"].exists()


# ------------------------------------------------------------ status + update
def test_status_before_and_after_install(env):
    registry = env["registry"]
    before = installer.status(registry)
    assert before["installed"] is False
    assert before["manifest_valid"] is False
    assert before["host_exe_present"] is False
    assert before["registered_browsers"] == []
    assert before["manifest"] is None
    assert all(value is None for value in before["registry"].values())

    install_default(env)
    after = installer.status(registry)
    assert after["installed"] is True
    assert after["manifest_valid"] is True
    assert after["host_exe_present"] is True
    assert after["desktop_exe_present"] is True
    assert after["manifest"] == str(env["manifest"])
    assert after["registered_browsers"] == list(DEFAULT_REGISTER_BROWSERS)
    assert after["config"]["host_exe"] == str(env["host_exe"])

    # A host executable that was moved/deleted flips the status flags.
    env["host_exe"].unlink()
    broken = installer.status(registry)
    assert broken["installed"] is False
    assert broken["host_exe_present"] is False
    # The manifest itself is still syntactically valid and points at the
    # configured path; only the executable is missing.
    assert broken["manifest_valid"] is True


def test_status_detects_hand_edited_or_mismatched_manifest(env):
    install_default(env, browsers=["chrome"])
    data = json.loads(env["manifest"].read_text(encoding="utf-8"))
    data["allowed_origins"] = []
    env["manifest"].write_text(json.dumps(data), encoding="utf-8")
    assert installer.status(env["registry"])["manifest_valid"] is False

    data = json.loads(env["manifest"].read_text(encoding="utf-8"))
    data["allowed_origins"] = ["chrome-extension://" + DEFAULT_EXTENSION_ID + "/"]
    data["path"] = "C:\\elsewhere\\host.exe"
    env["manifest"].write_text(json.dumps(data), encoding="utf-8")
    assert installer.status(env["registry"])["manifest_valid"] is False


def test_reinstall_updates_registration_to_new_host_location(env, tmp_path):
    install_default(env)
    new_host = tmp_path / "NewLocation" / "downly_native_host.exe"
    new_host.parent.mkdir()
    new_host.write_bytes(b"MZ new")
    install_default(env, host_exe=new_host.resolve())

    chromium = json.loads(env["manifest"].read_text(encoding="utf-8"))
    assert chromium["path"] == str(new_host.resolve())
    firefox = json.loads(env["firefox_manifest"].read_text(encoding="utf-8"))
    assert firefox["path"] == str(new_host.resolve())
    assert json.loads(env["config"].read_text(encoding="utf-8"))["host_exe"] == str(new_host.resolve())


# ------------------------------------------------------------------ uninstall
def test_uninstall_removes_everything_it_registered(env):
    install_default(env)
    registry = env["registry"]
    # Simulate host state files written while downloads ran.
    downloads = env["local"] / "Downly" / "native-host" / "downloads.json"
    downloads.write_text('{"version":1,"records":{}}', encoding="utf-8")
    lock = env["local"] / "Downly" / "native-host" / "downloads.lock"
    lock.write_bytes(b"")
    # Unrelated files in the data dir must survive (e.g. saved library/media,
    # logs, runtime metadata).
    keep = env["local"] / "Downly" / "logs"
    keep.mkdir()
    (keep / "host.log").write_text("log", encoding="utf-8")
    keep2 = env["local"] / "Downly" / "native-host" / "notes.txt"
    keep2.write_text("keep me", encoding="utf-8")

    result = installer.uninstall(registry)
    assert result["removed_registry"] == list(DEFAULT_REGISTER_BROWSERS)
    assert result["missing_registry"] == []
    assert set(result["removed_files"]) == {
        f"{HOST_NAME}.json",
        f"{HOST_NAME}.firefox.json",
        "host-config.json",
        "downloads.json",
        "downloads.lock",
    }
    assert registry.values == {}
    assert not env["manifest"].exists()
    assert not env["firefox_manifest"].exists()
    assert not env["config"].exists()
    assert not downloads.exists() and not lock.exists()
    # Manifest dir was empty and is removed; native-host dir still holds notes.
    assert not env["manifest"].parent.exists()
    assert keep2.exists() and (keep / "host.log").exists()

    status = installer.status(registry)
    assert status["installed"] is False
    assert status["registered_browsers"] == []


def test_uninstall_is_idempotent_when_nothing_is_installed(env):
    result = installer.uninstall(env["registry"])
    assert result["removed_registry"] == []
    assert result["missing_registry"] == list(DEFAULT_REGISTER_BROWSERS)
    assert result["removed_files"] == []
    assert env["registry"].values == {}


def test_uninstall_firefox_only_keeps_chromium_manifest_and_config(env):
    install_default(env)
    result = installer.uninstall(env["registry"], browsers=["firefox"])
    assert result["removed_registry"] == ["firefox"]
    assert result["missing_registry"] == []
    assert result["removed_files"] == [f"{HOST_NAME}.firefox.json"]
    assert env["manifest"].exists()
    assert env["config"].exists()
    assert not env["firefox_manifest"].exists()
    assert f"{FIREFOX_REGISTRY_PATH}\\{HOST_NAME}" not in env["registry"].values
    # Chromium registrations remain intact.
    assert env["registry"].values[f"{CHROMIUM_REGISTRY_PATHS['chrome']}\\{HOST_NAME}"] == str(env["manifest"])


def test_uninstall_chromium_only_keeps_manifest_for_other_browsers(env):
    install_default(env, browsers=["edge", "firefox"])
    result = installer.uninstall(env["registry"], browsers=["edge"])
    assert result["removed_registry"] == ["edge"]
    assert result["removed_files"] == []
    assert env["manifest"].exists()
    assert env["firefox_manifest"].exists()
    assert env["config"].exists()
    assert f"{CHROMIUM_REGISTRY_PATHS['edge']}\\{HOST_NAME}" not in env["registry"].values
    assert env["registry"].values[f"{FIREFOX_REGISTRY_PATH}\\{HOST_NAME}"] == str(env["firefox_manifest"])


def test_uninstall_partial_cleans_stale_registration_from_older_browser_list(env):
    install_default(env)
    # Simulate an older build that only knew about Chrome/Edge.
    env["registry"].values = {
        f"{CHROMIUM_REGISTRY_PATHS['chrome']}\\{HOST_NAME}": str(env["manifest"]),
        f"{CHROMIUM_REGISTRY_PATHS['edge']}\\{HOST_NAME}": str(env["manifest"]),
        f"{FIREFOX_REGISTRY_PATH}\\{HOST_NAME}": str(env["firefox_manifest"]),
    }
    result = installer.uninstall(env["registry"])
    assert sorted(result["removed_registry"]) == ["chrome", "edge", "firefox"]
    assert len(result["missing_registry"]) == len(DEFAULT_REGISTER_BROWSERS) - 3
    assert env["registry"].values == {}


# ------------------------------------------------------------------ discovery
def test_find_host_exe_prefers_explicit_then_env_then_bundled(env, tmp_path, monkeypatch):
    explicit = tmp_path / "explicit" / "downly_native_host.exe"
    explicit.parent.mkdir()
    explicit.write_bytes(b"MZ")
    assert installer.find_host_exe(str(explicit)) == explicit.resolve()

    from_env = tmp_path / "from-env" / "downly_native_host.exe"
    from_env.parent.mkdir()
    from_env.write_bytes(b"MZ")
    monkeypatch.setenv("DOWNLY_NATIVE_HOST_EXE", str(from_env))
    # Explicit path still wins over the environment override.
    assert installer.find_host_exe(str(explicit)) == explicit.resolve()
    assert installer.find_host_exe() == from_env.resolve()

    monkeypatch.delenv("DOWNLY_NATIVE_HOST_EXE")
    # A non-.exe path is never accepted.
    txt = tmp_path / "host.exe.txt"
    txt.write_text("x", encoding="utf-8")
    monkeypatch.setenv("DOWNLY_NATIVE_HOST_EXE", str(txt))
    assert installer.find_host_exe() != txt


def test_find_host_exe_uses_sibling_in_frozen_mode(tmp_path, monkeypatch):
    bundle = tmp_path / "install" / "DOWNLY.exe"
    sibling = tmp_path / "install" / "downly_native_host.exe"
    sibling.parent.mkdir(parents=True)
    sibling.write_bytes(b"MZ")
    monkeypatch.setattr(installer.sys, "frozen", True, raising=False)
    monkeypatch.setattr(installer.sys, "executable", str(bundle))
    monkeypatch.delenv("DOWNLY_NATIVE_HOST_EXE", raising=False)
    assert installer.find_host_exe() == sibling.resolve()


def test_find_desktop_exe_candidate_order(env, tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "_registry_desktop_candidates", lambda: [])
    default = env["local"] / "Programs" / "Downly" / "DOWNLY.exe"
    default.parent.mkdir(parents=True)
    default.write_bytes(b"MZ default")
    explicit = tmp_path / "custom" / "DOWNLY.exe"
    explicit.parent.mkdir()
    explicit.write_bytes(b"MZ explicit")
    # A wrongly named exe is never accepted.
    bad = tmp_path / "custom" / "Other.exe"
    bad.write_bytes(b"MZ bad")

    assert installer.find_desktop_exe(str(bad)) == default
    assert installer.find_desktop_exe(str(explicit)) == explicit

    from_env = tmp_path / "env" / "DOWNLY.exe"
    from_env.parent.mkdir()
    from_env.write_bytes(b"MZ env")
    monkeypatch.setenv("DOWNLY_EXE_PATH", str(from_env))
    assert installer.find_desktop_exe() == from_env
    assert installer.find_desktop_exe(str(explicit)) == explicit

    # The saved host-config is consulted after env override.
    install_default(env, browsers=["chrome"])
    config = json.loads(env["config"].read_text(encoding="utf-8"))
    config["desktop_exe"] = str(explicit)
    env["config"].write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.delenv("DOWNLY_EXE_PATH")
    assert installer.find_desktop_exe() == explicit

    # Registry-discovered candidates are used when nothing else exists.
    for path in (default, explicit, env["desktop_exe"]):
        path.unlink()
    reg_exe = tmp_path / "registered" / "DOWNLY.exe"
    reg_exe.parent.mkdir()
    reg_exe.write_bytes(b"MZ reg")
    env["config"].unlink()
    monkeypatch.setattr(installer, "_registry_desktop_candidates", lambda: [reg_exe])
    assert installer.find_desktop_exe() == reg_exe


# ------------------------------------------------------------------------ CLI
def test_cli_install_status_and_uninstall_with_fake_registry(env, monkeypatch, capsys):
    registry = env["registry"]
    monkeypatch.setattr(installer, "WinRegistryBackend", lambda: registry)
    monkeypatch.setattr(installer, "find_host_exe", lambda explicit=None: env["host_exe"])
    monkeypatch.setattr(installer, "find_desktop_exe", lambda explicit=None: env["desktop_exe"])

    code = installer.main(["install", "--extension-id", EXTRA_ID, "--browsers", "chrome,edge"])
    out = capsys.readouterr().out
    assert code == 0
    assert "registered" in out
    assert str(env["host_exe"]) in out
    assert "Browsers:  chrome, edge" in out
    assert EXTRA_ID in json.loads(env["config"].read_text(encoding="utf-8"))["extension_ids"]

    code = installer.main(["status", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["installed"] is True
    assert payload["manifest_valid"] is True
    assert payload["registered_browsers"] == ["chrome", "edge"]

    code = installer.main(["status"])
    human = capsys.readouterr().out
    assert code == 0
    assert "Installed: yes" in human
    assert "Registered browsers: chrome, edge" in human

    code = installer.main(["uninstall"])
    out = capsys.readouterr().out
    assert code == 0
    assert "unregistered" in out
    assert "Registry entries removed: chrome, edge" in out

    code = installer.main(["status"])
    out = capsys.readouterr().out
    assert code == 1
    assert "Installed: no" in out


def test_cli_uninstall_subset_and_errors(env, monkeypatch, capsys):
    registry = env["registry"]
    monkeypatch.setattr(installer, "WinRegistryBackend", lambda: registry)
    monkeypatch.setattr(installer, "find_host_exe", lambda explicit=None: env["host_exe"])
    monkeypatch.setattr(installer, "find_desktop_exe", lambda explicit=None: env["desktop_exe"])

    assert installer.main(["install"]) == 0
    capsys.readouterr()
    assert installer.main(["uninstall", "--browsers", "firefox"]) == 0
    out = capsys.readouterr().out
    assert "Registry entries removed: firefox" in out
    assert env["manifest"].exists()

    # Invalid browser names fail with a clear message and exit code 2.
    assert installer.main(["install", "--browsers", "netscape"]) == 2
    err = capsys.readouterr().err
    assert "Unknown browser 'netscape'" in err

    # A missing host executable is reported and changes nothing.
    monkeypatch.setattr(installer, "find_host_exe", lambda explicit=None: None)
    before = dict(registry.values)
    assert installer.main(["install"]) == 2
    err = capsys.readouterr().err
    assert "downly_native_host.exe was not found" in err
    assert registry.values == before

    # Real host check with a bad extension ID fails cleanly.
    monkeypatch.setattr(installer, "find_host_exe", lambda explicit=None: env["host_exe"])
    assert installer.main(["install", "--extension-id", "bad"]) == 2
    err = capsys.readouterr().err
    assert "Invalid Chromium extension ID" in err

    # Unparseable arguments exit via argparse (code 2).
    with pytest.raises(SystemExit) as excinfo:
        installer.main(["install", "--no-such-flag"])
    assert excinfo.value.code == 2


# ------------------------------------------------------- real HKCU round-trip
@pytest.mark.skipif(os.name != "nt", reason="Windows registry integration test")
def test_winregistry_backend_round_trip_under_hkcu():
    """Exercise the real winreg code path against a throwaway HKCU test key."""
    import winreg

    backend = installer.WinRegistryBackend()
    parent = rf"Software\DownlyNativeHostTest_{os.getpid()}_{time.time_ns()}"
    key = rf"{parent}\hosts"
    try:
        assert backend.get_value(key) is None
        assert backend.delete_value(key) is False

        backend.set_value(key, r"C:\Users\tester\manifest.json")
        assert backend.get_value(key) == r"C:\Users\tester\manifest.json"
        backend.set_value(key, r"C:\Users\tester\manifest-v2.json")
        assert backend.get_value(key) == r"C:\Users\tester\manifest-v2.json"

        assert backend.delete_value(key) is True
        assert backend.get_value(key) is None
        assert backend.delete_value(key) is False

        # Empty key removal: recreate, remove the value, then delete the key.
        backend.set_value(key, r"C:\x.json")
        assert backend.delete_value(key) is True
        assert backend.delete_key_if_empty(key) is True
        with pytest.raises(OSError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, parent)
        except OSError:
            pass
