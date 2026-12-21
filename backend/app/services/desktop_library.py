"""Local download library for the DOWNLY desktop app.

Completed extraction jobs can be saved into a real folder on the user's PC
(``Downloads/DOWNLY`` by default) and managed from the in-app "Recent Downloads"
page. The library index stores file metadata only — never pasted/source URLs.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Optional

from app.core.config import Settings
from app.core.exceptions import DownlyError

logger = logging.getLogger("downly.library")

_LOCK = threading.RLock()
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MAX_INDEX_ENTRIES = 300


def ensure_library_access(settings: Settings) -> None:
    """Reject local file/library endpoints on a remote production deployment."""
    if not settings.desktop_features_allowed:
        raise DownlyError(
            "Recent downloads are only available in the DOWNLY desktop app.",
            code="desktop_only",
            status_code=403,
            detail="This server is not running as the local desktop application.",
        )


_FOLDER_PICKER_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$code = @'
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class DownlyFolderPicker
{
    [ComImport, Guid("DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7")]
    private class FileOpenDialogRCW { }

    [ComImport, Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IShellItem
    {
        void BindToHandler(IntPtr pbc, ref Guid bhid, ref Guid riid, out IntPtr ppv);
        void GetParent(out IShellItem ppsi);
        void GetDisplayName(uint sigdnName, out IntPtr ppszName);
        void GetAttributes(uint sfgaoMask, out uint psfgaoAttribs);
        void Compare(IShellItem psi, uint hint, out int piOrder);
    }

    [ComImport, Guid("42f85136-db7e-439c-85f1-e4075d135fc8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IFileDialog
    {
        [PreserveSig] int Show(IntPtr parent);
        void SetFileTypes(uint cFileTypes, IntPtr rgFilterSpec);
        void SetFileTypeIndex(uint iFileType);
        void GetFileTypeIndex(out uint piFileType);
        void Advise(IntPtr pfde, out uint pdwCookie);
        void Unadvise(uint dwCookie);
        void SetOptions(uint fos);
        void GetOptions(out uint pfos);
        void SetDefaultFolder(IShellItem psi);
        void SetFolder(IShellItem psi);
        void GetFolder(out IShellItem ppsi);
        void GetCurrentSelection(out IShellItem ppsi);
        void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string pszName);
        void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string pszName);
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string pszTitle);
        void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string pszText);
        void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string pszLabel);
        void GetResult(out IShellItem ppsi);
        void AddPlace(IShellItem psi, int fdap);
        void SetDefaultExtension([MarshalAs(UnmanagedType.LPWStr)] string pszDefaultExtension);
        void Close(int hr);
        void SetClientGuid(ref Guid guid);
        void ClearClientData();
        void SetFilter(IntPtr pFilter);
    }

    private delegate bool EnumThreadDelegate(IntPtr hWnd, IntPtr lParam);

    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = true)]
    private static extern int SHCreateItemFromParsingName(string pszPath, IntPtr pbc, ref Guid riid, out IShellItem ppv);

    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    private static extern bool EnumThreadWindows(uint dwThreadId, EnumThreadDelegate lpfn, IntPtr lParam);

    [DllImport("kernel32.dll")]
    private static extern uint GetCurrentThreadId();

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool BringWindowToTop(IntPtr hWnd);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

    // The dialog is owned by the foreground window, but Windows can still refuse
    // focus (e.g. while the launching app is busy), which would leave the dialog
    // hidden behind the app and the UI stuck on "Choosing folder...". Bring it
    // to the front as soon as it appears.
    private static void ActivateWhenReady(uint threadId)
    {
        for (int attempt = 0; attempt < 60; attempt++)
        {
            System.Threading.Thread.Sleep(100);
            IntPtr dialog = IntPtr.Zero;
            EnumThreadDelegate callback = (hWnd, lParam) =>
            {
                if (!IsWindowVisible(hWnd)) return true;
                var className = new StringBuilder(64);
                GetClassName(hWnd, className, className.Capacity);
                if (className.ToString() == "#32770")
                {
                    dialog = hWnd;
                    return false;
                }
                return true;
            };
            EnumThreadWindows(threadId, callback, IntPtr.Zero);
            if (dialog != IntPtr.Zero)
            {
                BringWindowToTop(dialog);
                SetForegroundWindow(dialog);
                return;
            }
        }
    }

    private const uint FOS_PICKFOLDERS = 0x00000020;
    private const uint FOS_FORCEFILESYSTEM = 0x00000040;
    private const uint FOS_PATHMUSTEXIST = 0x00000800;
    private const uint FOS_NOCHANGEDIR = 0x00000008;
    private const uint SIGDN_FILESYSPATH = 0x80058000;

    public static string Pick(string title, string initial)
    {
        var dialog = (IFileDialog)new FileOpenDialogRCW();
        try
        {
            dialog.SetOptions(FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST | FOS_NOCHANGEDIR);
            if (!string.IsNullOrEmpty(title)) dialog.SetTitle(title);
            if (!string.IsNullOrEmpty(initial) && System.IO.Directory.Exists(initial))
            {
                var iid = new Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe");
                IShellItem folder;
                if (SHCreateItemFromParsingName(initial, IntPtr.Zero, ref iid, out folder) == 0 && folder != null)
                {
                    dialog.SetFolder(folder);
                    Marshal.ReleaseComObject(folder);
                }
            }
            uint threadId = GetCurrentThreadId();
            var activator = new System.Threading.Thread(() => ActivateWhenReady(threadId));
            activator.IsBackground = true;
            activator.Start();
            int hr = dialog.Show(GetForegroundWindow());
            if (hr != 0) return null;
            IShellItem result;
            dialog.GetResult(out result);
            try
            {
                IntPtr pszPath;
                result.GetDisplayName(SIGDN_FILESYSPATH, out pszPath);
                try { return Marshal.PtrToStringUni(pszPath); }
                finally { Marshal.FreeCoTaskMem(pszPath); }
            }
            finally { Marshal.ReleaseComObject(result); }
        }
        finally
        {
            Marshal.ReleaseComObject(dialog);
        }
    }
}
'@
Add-Type -TypeDefinition $code -Language CSharp
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$result = [DownlyFolderPicker]::Pick($env:DOWNLY_PICKER_TITLE, $env:DOWNLY_PICKER_INITIAL)
if ($null -ne $result -and $result.Length -gt 0) { [Console]::Out.WriteLine($result) }
"""

_FOLDER_PICKER_TITLE = "Choose where DOWNLY saves downloads"


def _preferences_file(settings: Settings) -> Path:
    directory = settings.library_index_directory
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "preferences.json"


def _read_preferences(settings: Settings) -> dict[str, Any]:
    try:
        raw = json.loads(_preferences_file(settings).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write_preferences(settings: Settings, preferences: dict[str, Any]) -> None:
    path = _preferences_file(settings)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(preferences, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def preferred_downloads_dir(settings: Settings) -> str:
    """Return the user-chosen downloads folder saved in preferences, if any."""
    value = _read_preferences(settings).get("downloads_dir")
    return value.strip() if isinstance(value, str) else ""


def downloads_directory(settings: Settings) -> Path:
    """Resolve the active downloads folder (user's choice, or the default)."""
    preferred = preferred_downloads_dir(settings)
    if preferred:
        directory = Path(preferred).expanduser()
        try:
            directory.mkdir(parents=True, exist_ok=True)
            return directory
        except OSError:
            logger.warning(
                "Chosen downloads folder is unavailable (%s); using the default folder instead.",
                directory,
            )
    directory = settings.downloads_directory
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _index_file(settings: Settings) -> Path:
    directory = settings.library_index_directory
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "library.json"


def _read_index(settings: Settings) -> list[dict[str, Any]]:
    path = _index_file(settings)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = raw.get("entries") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        return []
    return [item for item in entries if isinstance(item, dict) and item.get("id")]


def _write_index(settings: Settings, entries: list[dict[str, Any]]) -> None:
    path = _index_file(settings)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps({"entries": entries[:_MAX_INDEX_ENTRIES]}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _safe_filename(filename: str) -> str:
    name = os.path.basename((filename or "").strip()) or "downly_media.bin"
    name = _INVALID_FILENAME_CHARS.sub("_", name).strip(" .")
    if not name:
        name = "downly_media.bin"
    stem, ext = os.path.splitext(name)
    if not stem:
        stem, ext = "downly_media", ext or ".bin"
    stem = stem[:96].rstrip(" .") or "downly_media"
    ext = ext[:16]
    return f"{stem}{ext}"


def _unique_destination(directory: Path, filename: str) -> Path:
    safe_name = _safe_filename(filename)
    stem, ext = os.path.splitext(safe_name)
    candidate = directory / safe_name
    counter = 2
    while candidate.exists():
        candidate = directory / f"{stem} ({counter}){ext}"
        counter += 1
    return candidate


def _resolve_entry_path(entry: dict[str, Any], settings: Settings) -> Path:
    root = downloads_directory(settings).resolve()
    raw_path = str(entry.get("path") or "")
    candidate = Path(raw_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise DownlyError(
            "Library file is outside the DOWNLY downloads folder.",
            code="library_invalid_path",
            status_code=400,
        ) from exc
    return candidate


def _find_entry(entries: list[dict[str, Any]], entry_id: str) -> tuple[int, dict[str, Any]]:
    for index, entry in enumerate(entries):
        if entry.get("id") == entry_id:
            return index, entry
    raise DownlyError(
        "Downloaded file was not found in your recent library.",
        code="library_entry_not_found",
        status_code=404,
        detail="Refresh the Recent Downloads list and try again.",
    )


# ------------------------------------------------------------------ core API
def save_downloaded_file(
    file_path: str,
    filename: str,
    mime_type: str,
    *,
    title: str = "Downloaded media",
    platform: str = "unknown",
    settings: Settings,
) -> dict[str, Any]:
    """Move a completed job file into the local DOWNLY downloads folder."""
    source = Path(file_path)
    if not source.is_file():
        raise DownlyError(
            "Downloaded file is no longer available. Start the download again.",
            code="job_file_expired",
            status_code=410,
        )
    directory = downloads_directory(settings)
    destination = _unique_destination(directory, filename or source.name)
    size_bytes = source.stat().st_size
    entry = {
        "id": secrets.token_hex(8),
        "filename": destination.name,
        "title": (title or "Downloaded media").strip()[:240] or "Downloaded media",
        "platform": (platform or "unknown").strip().lower()[:24] or "unknown",
        "mime_type": mime_type or "application/octet-stream",
        "size_bytes": size_bytes,
        "saved_at": int(time.time()),
        "path": str(destination),
    }

    # Move first, index afterwards: indexing first made the file appear in
    # Recent Downloads while it was still being copied, and opening it then
    # gave players an incomplete file they refused to open.
    shutil.move(str(source), str(destination))
    try:
        saved_size = destination.stat().st_size
    except OSError:
        saved_size = -1
    if saved_size != size_bytes:
        destination.unlink(missing_ok=True)
        raise DownlyError(
            "The downloaded file could not be saved completely. Start the download again.",
            code="library_save_incomplete",
            status_code=502,
        )
    with _LOCK:
        entries = _read_index(settings)
        entries.insert(0, entry)
        _write_index(settings, entries)
    logger.info("Saved download to library: %s (%s bytes)", destination.name, size_bytes)
    return entry


def list_library(settings: Settings) -> dict[str, Any]:
    """Return existing library entries (newest first) and the downloads folder path."""
    directory = downloads_directory(settings)
    with _LOCK:
        entries = _read_index(settings)
        existing: list[dict[str, Any]] = []
        changed = False
        for entry in entries:
            path = Path(str(entry.get("path") or ""))
            try:
                resolved = _resolve_entry_path(entry, settings)
            except DownlyError:
                changed = True
                continue
            if not resolved.is_file():
                changed = True
                continue
            if not path.is_absolute():
                changed = True
            entry = {**entry, "path": str(resolved)}
            existing.append(entry)
        if changed:
            _write_index(settings, existing)
    existing.sort(key=lambda item: int(item.get("saved_at") or 0), reverse=True)
    return {
        "downloads_dir": str(directory),
        "entries": existing,
        "total_bytes": sum(int(item.get("size_bytes") or 0) for item in existing),
    }


def delete_library_entry(entry_id: str, settings: Settings) -> dict[str, Any]:
    with _LOCK:
        entries = _read_index(settings)
        index, entry = _find_entry(entries, entry_id)
        path = _resolve_entry_path(entry, settings)
        try:
            if path.is_file():
                path.unlink()
        except OSError as exc:
            raise DownlyError(
                "Could not delete the downloaded file. It may be open in another app.",
                code="library_delete_failed",
                status_code=409,
                detail="Close the file and try again.",
            ) from exc
        entries.pop(index)
        _write_index(settings, entries)
    return {"deleted": True, "id": entry_id}


def _open_local_path(path: Path) -> None:
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:  # pragma: no cover - packaged app targets Windows
        webbrowser.open(path.as_uri())


def _reveal_local_path(path: Path) -> None:
    if os.name == "nt":
        subprocess.Popen(["explorer", "/select,", str(path)])  # noqa: S603,S607
    else:  # pragma: no cover - packaged app targets Windows
        webbrowser.open(path.parent.as_uri())


def open_library_folder(settings: Settings) -> dict[str, Any]:
    directory = downloads_directory(settings)
    _open_local_path(directory)
    return {"opened": True, "downloads_dir": str(directory)}


def open_library_entry(entry_id: str, settings: Settings) -> dict[str, Any]:
    with _LOCK:
        _, entry = _find_entry(_read_index(settings), entry_id)
        path = _resolve_entry_path(entry, settings)
    if not path.is_file():
        raise DownlyError(
            "Downloaded file was moved or deleted from this folder.",
            code="library_file_missing",
            status_code=404,
        )
    _open_local_path(path)
    return {"opened": True, "id": entry_id, "filename": entry.get("filename")}


def reveal_library_entry(entry_id: str, settings: Settings) -> dict[str, Any]:
    with _LOCK:
        _, entry = _find_entry(_read_index(settings), entry_id)
        path = _resolve_entry_path(entry, settings)
    if not path.is_file():
        raise DownlyError(
            "Downloaded file was moved or deleted from this folder.",
            code="library_file_missing",
            status_code=404,
        )
    _reveal_local_path(path)
    return {"revealed": True, "id": entry_id, "filename": entry.get("filename")}


def set_downloads_directory(settings: Settings, raw_path: str) -> dict[str, Any]:
    """Change where future downloads are saved and persist the choice."""
    cleaned = (raw_path or "").strip().strip('"').strip("'")
    if not cleaned:
        raise DownlyError(
            "Choose a folder where DOWNLY should save downloads.",
            code="invalid_downloads_dir",
            status_code=400,
        )
    candidate = Path(os.path.expandvars(cleaned)).expanduser()
    if not candidate.is_absolute():
        raise DownlyError(
            "Choose a full folder path (for example C:\\Users\\You\\Videos).",
            code="invalid_downloads_dir",
            status_code=400,
        )
    try:
        candidate = candidate.resolve()
    except OSError:
        candidate = Path(os.path.abspath(candidate))
    if candidate.parent == candidate:
        raise DownlyError(
            "Choose a folder inside a drive, not the drive itself.",
            code="invalid_downloads_dir",
            status_code=400,
        )
    if candidate.exists() and not candidate.is_dir():
        raise DownlyError(
            "That path points to a file. Choose a folder instead.",
            code="invalid_downloads_dir",
            status_code=400,
        )

    previous = downloads_directory(settings)
    probe = candidate / f".downly-write-check-{secrets.token_hex(4)}"
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as exc:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass
        raise DownlyError(
            "DOWNLY cannot save files in that folder. Choose a folder you can write to.",
            code="downloads_dir_not_writable",
            status_code=400,
            detail=str(exc),
        ) from exc

    preferences = _read_preferences(settings)
    preferences["downloads_dir"] = str(candidate)
    _write_preferences(settings, preferences)
    changed = os.path.normcase(str(candidate)) != os.path.normcase(str(previous.resolve()))
    logger.info("Downloads folder set to: %s", candidate)

    listing = list_library(settings)
    listing.update({"selected": True, "changed": changed})
    return listing


def _pick_folder_windows(initial: Path, title: str = _FOLDER_PICKER_TITLE) -> Optional[str]:
    """Show the native Windows folder picker and return the chosen path (None if cancelled)."""
    powershell = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        raise DownlyError(
            "Windows PowerShell was not found, so the folder picker cannot open.",
            code="folder_picker_unavailable",
            status_code=503,
        )
    env = os.environ.copy()
    env["DOWNLY_PICKER_INITIAL"] = str(initial) if initial else ""
    env["DOWNLY_PICKER_TITLE"] = title
    # The picker is a multi-line script with a here-string, so run it from a
    # temporary .ps1 file (-File) instead of -Command to avoid quoting issues.
    script_dir = Path(tempfile.mkdtemp(prefix="downly_picker_"))
    script_path = script_dir / "folder_picker.ps1"
    try:
        script_path.write_text(_FOLDER_PICKER_SCRIPT, encoding="utf-8")
        try:
            completed = subprocess.run(  # noqa: S603
                [
                    powershell,
                    "-NoProfile",
                    "-STA",
                    "-WindowStyle",
                    "Hidden",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script_path),
                ],
                capture_output=True,
                timeout=600,
                env=env,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DownlyError(
                "The folder picker could not be opened. Try again.",
                code="folder_picker_failed",
                status_code=503,
                detail=str(exc),
            ) from exc
    finally:
        shutil.rmtree(script_dir, ignore_errors=True)
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        logger.warning("Folder picker failed (%s): %s", completed.returncode, stderr[:400])
        raise DownlyError(
            "The folder picker could not be opened. Try again.",
            code="folder_picker_failed",
            status_code=503,
            detail=stderr[:400] or None,
        )
    output = completed.stdout.decode("utf-8", errors="replace").strip()
    # PowerShell may emit a UTF-8 BOM before the picked path.
    output = output.lstrip("\ufeff")
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1] if lines else None


def choose_downloads_directory(settings: Settings) -> dict[str, Any]:
    """Open the native folder picker and apply the chosen downloads folder."""
    if os.name != "nt":
        raise DownlyError(
            "The folder picker is only available in the Windows desktop app.",
            code="folder_picker_unavailable",
            status_code=501,
        )
    current = downloads_directory(settings)
    picked = _pick_folder_windows(current, _FOLDER_PICKER_TITLE)
    if not picked:
        listing = list_library(settings)
        listing.update({"selected": False, "changed": False})
        return listing
    return set_downloads_directory(settings, picked)


def notify_desktop_refresh(settings: Settings) -> Optional[str]:
    """Hook reserved for future Windows shell integration (best-effort no-op)."""
    return None
