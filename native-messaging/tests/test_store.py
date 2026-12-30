"""Tests for the native host's per-user download metadata store."""

from __future__ import annotations

import json
import threading

from downly_host.store import STATE_VERSION, DownloadStore


def make_store(tmp_path):
    return DownloadStore(tmp_path / "downloads.json", tmp_path / "downloads.lock")


def record(job_id: str, created_ts: float, **extra):
    data = {"job_id": job_id, "status": "running", "created_ts": created_ts}
    data.update(extra)
    return data


def test_put_get_update_and_count(tmp_path):
    store = make_store(tmp_path)
    assert store.get("missing") is None
    assert store.list() == []
    assert store.count() == 0

    store.put(record("job1", 100.0, title="One"))
    store.put(record("job2", 200.0, title="Two"))
    assert store.count() == 2
    assert store.get("job1")["title"] == "One"

    # Returned copies do not mutate stored state.
    copy = store.get("job1")
    copy["title"] = "Changed"
    assert store.get("job1")["title"] == "One"

    def updater(current):
        assert current is not None
        return {**current, "status": "completed", "progress": 100}

    updated = store.update("job1", updater)
    assert updated["status"] == "completed"
    assert store.get("job1")["progress"] == 100

    # Updater returning None leaves the store untouched.
    assert store.update("job1", lambda current: None) is None
    assert store.update("unknown", lambda current: current) is None
    assert store.get("job1")["progress"] == 100


def test_list_sorts_by_creation_time_descending_and_honours_limit(tmp_path):
    store = make_store(tmp_path)
    for index, created in enumerate([50, 300, 100, 250, 200]):
        store.put(record(f"job{index}", float(created)))
    assert [item["job_id"] for item in store.list()] == ["job1", "job3", "job4", "job2", "job0"]
    assert [item["job_id"] for item in store.list(2)] == ["job1", "job3"]
    assert store.list(0) == []
    assert store.list(-5) == []


def test_state_file_is_atomic_valid_json_with_version(tmp_path):
    store = make_store(tmp_path)
    store.put(record("job1", 1.0))
    raw = (tmp_path / "downloads.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    assert data["version"] == STATE_VERSION
    assert list(data["records"]) == ["job1"]
    assert not list(tmp_path.glob("*.tmp"))
    assert (tmp_path / "downloads.lock").exists()


def test_corrupt_or_unexpected_state_is_treated_as_empty(tmp_path):
    state = tmp_path / "downloads.json"
    for garbage in ["{not json", "", "[]", json.dumps({"records": []}), json.dumps({"records": {"a": "nope"}})]:
        state.write_text(garbage, encoding="utf-8")
        store = make_store(tmp_path)
        assert store.list() == []
        assert store.count() == 0
        assert store.get("a") is None
        # A put repairs the file.
        store.put(record("job1", 5.0))
        assert store.count() == 1


def test_store_is_bounded_when_many_records_accumulate(tmp_path):
    store = make_store(tmp_path)
    for index in range(251):
        store.put(record(f"job{index:03d}", float(index)))
    # 251 records were added one-by-one; the 251st put triggers trimming on update only.
    assert store.count() == 251

    def touch(current):
        return {**current, "status": "completed"}

    store.update("job250", touch)
    remaining = store.list(500)
    assert len(remaining) == 200
    # The newest records survive.
    assert remaining[0]["job_id"] == "job250"
    assert "job000" not in {item["job_id"] for item in remaining}


def test_update_rejects_records_without_job_id(tmp_path):
    store = make_store(tmp_path)
    store.put({"status": "running"})
    assert store.count() == 0


def test_concurrent_updates_do_not_lose_writes(tmp_path):
    store = make_store(tmp_path)
    store.put(record("job1", 1.0, counter=0))
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker():
        try:
            barrier.wait(timeout=5)
            for _ in range(15):

                def increment(current):
                    assert current is not None
                    return {**current, "counter": int(current.get("counter", 0)) + 1}

                store.update("job1", increment)
        except BaseException as exc:  # pragma: no cover - only on failure
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not errors
    assert store.get("job1")["counter"] == 30
