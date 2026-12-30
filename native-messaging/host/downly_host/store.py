"""Persistent per-user download history for the native host.

The host process can be restarted by the browser at any time (service worker
suspension, browser restart), while download jobs live in the desktop engine.
This store keeps the small subset of metadata the extension needs for its
progress panel, Recent downloads list and Open file / Open folder actions.

Records deliberately never contain filesystem paths. Opening files goes
through the desktop library entry id.
"""

from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

from . import paths

STATE_VERSION = 1


class _FileLock:
    """Small cross-platform advisory lock around the JSON state file."""

    def __init__(self, target: Path) -> None:
        self._target = target
        self._fh = None

    def acquire(self) -> None:
        self._target.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self._target, "a+b")
        try:
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write(b"\0")
                fh.flush()
            fh.seek(0)
            if os.name == "nt":  # pragma: no cover - exercised on Windows
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
            else:  # pragma: no cover - POSIX fallback for CI
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        except Exception:
            fh.close()
            raise
        self._fh = fh

    def release(self) -> None:
        fh = self._fh
        self._fh = None
        if fh is None:
            return
        try:
            fh.seek(0)
            if os.name == "nt":  # pragma: no cover - exercised on Windows
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            fh.close()


class DownloadStore:
    def __init__(self, state_file: Optional[Path] = None, lock_file: Optional[Path] = None) -> None:
        self._state_file = state_file or paths.downloads_state_file()
        self._lock_file = lock_file or paths.downloads_lock_file()

    @contextmanager
    def _locked(self) -> Iterator[None]:
        lock = _FileLock(self._lock_file)
        lock.acquire()
        try:
            yield
        finally:
            lock.release()

    def _read(self) -> dict[str, Any]:
        try:
            raw = self._state_file.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, ValueError, TypeError):
            return {"version": STATE_VERSION, "records": {}}
        if not isinstance(data, dict) or not isinstance(data.get("records"), dict):
            return {"version": STATE_VERSION, "records": {}}
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._state_file.with_name(f".{self._state_file.name}.{os.getpid()}.{time.time_ns()}.tmp")
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        try:
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, self._state_file)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass

    def put(self, record: dict[str, Any]) -> None:
        job_id = record.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            return
        with self._locked():
            data = self._read()
            data["records"][job_id] = record
            data["version"] = STATE_VERSION
            self._write(data)

    def get(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._locked():
            record = self._read()["records"].get(job_id)
            return dict(record) if isinstance(record, dict) else None

    def update(self, job_id: str, updater: Callable[[Optional[dict[str, Any]]], Optional[dict[str, Any]]]) -> Optional[dict[str, Any]]:
        """Atomically load, transform and persist one record."""
        with self._locked():
            data = self._read()
            current = data["records"].get(job_id)
            current = dict(current) if isinstance(current, dict) else None
            updated = updater(current)
            if updated is None:
                return None
            data["records"][job_id] = updated
            data["version"] = STATE_VERSION
            # Keep the file bounded even if it is edited by old builds.
            if len(data["records"]) > 250:
                ordered = sorted(
                    data["records"].values(),
                    key=lambda item: float(item.get("created_ts") or 0) if isinstance(item, dict) else 0,
                    reverse=True,
                )[:200]
                data["records"] = {item["job_id"]: item for item in ordered if isinstance(item, dict) and item.get("job_id")}
            self._write(data)
            return dict(updated)

    def list(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._locked():
            records = [dict(item) for item in self._read()["records"].values() if isinstance(item, dict)]
        records.sort(key=lambda item: float(item.get("created_ts") or 0), reverse=True)
        return records[: max(0, limit)]

    def count(self) -> int:
        with self._locked():
            records = self._read()["records"]
            return sum(1 for value in records.values() if isinstance(value, dict))
