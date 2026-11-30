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
