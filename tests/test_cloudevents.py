import pytest

from softwareworkbench.cloudevents import from_cloudevent, to_cloudevent
from softwareworkbench.runtime import Event


def test_committed_event_round_trips_as_cloud_event():
    event = Event("effect.succeeded", {"answer": "ok"}).seal(4)
    document = to_cloudevent(event, source="urn:softwareworkbench:test")
    assert document["specversion"] == "1.0"
    assert from_cloudevent(document) == event


def test_cloud_event_requires_core_attributes():
    with pytest.raises(ValueError):
        from_cloudevent({"specversion": "1.0"})
