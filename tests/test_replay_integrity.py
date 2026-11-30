import pytest

from softwareworkbench.events import ExecutionReplayer
from softwareworkbench.runtime import Event


def test_replayer_rejects_tampered_event():
    event = Event("run.started", {"goal": "goal", "run_id": "id"}).seal(1)
    tampered = Event(event.kind, {"goal": "changed", "run_id": "id"}, event.sequence, event.event_id)
    with pytest.raises(ValueError, match="integrity"):
        ExecutionReplayer().verify((tampered,))


def test_replayer_accepts_sealed_ordered_events():
    events = (Event("run.started", {"goal": "goal", "run_id": "id"}).seal(1),)
    assert ExecutionReplayer().verify(events) == events
