import asyncio

from softwareworkbench.events import AsyncEventReplayDispatcher, AsyncInMemoryEventBus
from softwareworkbench.runtime import EventLog
from softwareworkbench.runtime import Event


def test_async_event_bus_supports_async_consumers():
    received = []

    async def handler(event):
        received.append(event.event_id)

    bus = AsyncInMemoryEventBus()
    bus.subscribe(handler)
    event = Event("input", {}).seal(1)
    asyncio.run(bus.publish_async(event))
    assert received == [event.event_id]


def test_async_replay_dispatcher_verifies_and_republishes_events():
    async def run():
        log = EventLog()
        log.append(Event("input", {"value": 1}))
        received = []
        bus = AsyncInMemoryEventBus()
        bus.subscribe(lambda event: received.append(event))
        count = await AsyncEventReplayDispatcher(bus).dispatch(log.all())
        return count, received, log.all()

    count, received, events = asyncio.run(run())
    assert count == 1
    assert received == list(events)


def test_async_event_bus_snapshots_handlers_deterministically():
    async def run():
        bus = AsyncInMemoryEventBus()
        received = []
        bus.subscribe(lambda event: received.append(event.kind))
        await bus.publish_async(Event("first", {}))
        bus.subscribe(lambda event: received.append("second"))
        await bus.publish_async(Event("second", {}))
        return received

    assert asyncio.run(run()) == ["first", "second", "second"]


def test_async_event_bus_sync_publish_completes_async_consumers():
    received = []

    async def handler(event):
        await asyncio.sleep(0)
        received.append(event.kind)

    bus = AsyncInMemoryEventBus()
    bus.subscribe(handler)
    bus.publish(Event("sync", {}))
    assert received == ["sync"]
