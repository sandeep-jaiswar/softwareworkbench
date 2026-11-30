import asyncio

from softwareworkbench.events import AsyncInMemoryEventBus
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
