from concurrent.futures import ThreadPoolExecutor

from softwareworkbench.runtime import Event, EventLog
from softwareworkbench.storage import JsonlEventLog


def _append(log, index):
    return log.append(Event("input", {"index": index}))


def test_in_memory_log_serializes_concurrent_appends():
    log = EventLog()
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda index: _append(log, index), range(20)))
    assert [event.sequence for event in log.all()] == list(range(1, 21))


def test_jsonl_log_serializes_concurrent_appends(tmp_path):
    log = JsonlEventLog(tmp_path / "events.jsonl")
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda index: _append(log, index), range(20)))
    assert [event.sequence for event in log.all()] == list(range(1, 21))
    assert len(JsonlEventLog(log.path).all()) == 20


def test_jsonl_logs_sharing_a_path_preserve_sequence_integrity(tmp_path):
    path = tmp_path / "events.jsonl"
    logs = [JsonlEventLog(path), JsonlEventLog(path)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda index: logs[index % 2].append(Event("input", {"index": index})), range(20)))
    assert [event.sequence for event in JsonlEventLog(path).all()] == list(range(1, 21))


def test_event_log_snapshot_is_safe_during_concurrent_appends():
    log = EventLog()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(_append, log, index) for index in range(20)]
        snapshots = [log.all()]
        for future in futures:
            future.result()
            snapshots.append(log.all())
    assert all(tuple(event.sequence for event in snapshot) == tuple(range(1, len(snapshot) + 1))
               for snapshot in snapshots)
