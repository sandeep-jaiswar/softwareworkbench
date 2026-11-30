from softwareworkbench.events import EventReplayDispatcher, IdempotentConsumer, InMemoryEventBus
from softwareworkbench.runtime import Event, EventLog


def test_replay_dispatcher_republishes_without_running_effects():
    log = EventLog()
    log.append(Event("input", {"value": 1}))
    received = []
    bus = InMemoryEventBus()
    bus.subscribe(IdempotentConsumer("projection", received.append))
    dispatcher = EventReplayDispatcher(bus)
    assert dispatcher.dispatch(log.all()) == 1
    assert dispatcher.dispatch(log.all()) == 1
    assert received == list(log.all())
