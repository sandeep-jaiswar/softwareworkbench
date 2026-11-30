import pytest

from softwareworkbench.cloudevents import CloudEventPublisher, from_cloudevent, to_cloudevent
from softwareworkbench.runtime import Event


def test_committed_event_round_trips_as_cloud_event():
    event = Event("effect.succeeded", {"answer": "ok"}).seal(4)
    document = to_cloudevent(event, source="urn:softwareworkbench:test")
    assert document["specversion"] == "1.0"
    assert from_cloudevent(document) == event


def test_cloud_event_requires_core_attributes():
    with pytest.raises(ValueError):
        from_cloudevent({"specversion": "1.0"})


def test_cloud_event_rejects_weak_identity_and_sequence_types():
    event = Event("input", {}).seal(1)
    document = to_cloudevent(event)
    document["subject"] = "0"
    with pytest.raises(ValueError, match="sequence"):
        from_cloudevent(document)
    document = to_cloudevent(event)
    document["id"] = 7
    with pytest.raises(ValueError, match="identity"):
        from_cloudevent(document)


def test_cloud_event_rejects_tampered_committed_content():
    event = Event("input", {"value": 1}).seal(1)
    document = to_cloudevent(event)
    document["data"]["value"] = 2
    assert event.payload["value"] == 1
    with pytest.raises(ValueError, match="event ID"):
        from_cloudevent(document)


def test_cloud_event_ingress_preserves_event_redaction():
    event = Event("input", {"api_key": "secret", "value": 1}).seal(1)
    received = from_cloudevent(to_cloudevent(event))
    assert received.payload["api_key"] == "[REDACTED]"


def test_cloudevent_publisher_preserves_committed_identity():
    event = Event("input", {"value": 1}).seal(1)
    received = []
    CloudEventPublisher(received.append, source="test").publish(event)
    assert received[0]["id"] == event.event_id
    assert received[0]["source"] == "test"


def test_async_cloudevent_publisher_offloads_sync_sink():
    import asyncio
    import threading

    event = Event("input", {}).seal(1)
    loop_thread = threading.get_ident()
    sink_threads = []

    def sink(document):
        sink_threads.append(threading.get_ident())

    async def publish():
        await CloudEventPublisher(sink).publish_async(event)

    asyncio.run(publish())
    assert sink_threads[0] != loop_thread
