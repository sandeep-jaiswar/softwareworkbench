from softwareworkbench.events import IdempotentConsumer, JsonlReceiptStore
from softwareworkbench.runtime import Event


def test_failed_consumer_can_retry_before_receipt_commit():
    attempts = []

    def handler(event):
        attempts.append(event.event_id)
        if len(attempts) == 1:
            raise RuntimeError("temporary")

    consumer = IdempotentConsumer("projection", handler)
    event = Event("x", {}).seal(1)
    try:
        consumer(event)
    except RuntimeError:
        pass
    consumer(event)
    consumer(event)
    assert attempts == [event.event_id, event.event_id]


def test_jsonl_receipts_survive_store_reload(tmp_path):
    event = Event("x", {}).seal(1)
    path = tmp_path / "receipts.jsonl"
    first = JsonlReceiptStore(path)
    consumer = IdempotentConsumer("projection", lambda _: None, receipts=first)
    consumer(event)
    second = JsonlReceiptStore(path)
    called = []
    IdempotentConsumer("projection", called.append, receipts=second)(event)
    assert called == []


def test_jsonl_receipt_commit_is_idempotent_on_repeat(tmp_path):
    path = tmp_path / "receipts.jsonl"
    store = JsonlReceiptStore(path)
    assert store.claim("projection", "event-1")
    store.commit("projection", "event-1")
    store.commit("projection", "event-1")
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1


def test_jsonl_receipt_stores_reload_commits_across_instances(tmp_path):
    path = tmp_path / "receipts.jsonl"
    first = JsonlReceiptStore(path)
    second = JsonlReceiptStore(path)
    assert first.claim("projection", "event-1")
    first.commit("projection", "event-1")
    assert not second.claim("projection", "event-1")
