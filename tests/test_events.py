from softwareworkbench.events import ExecutionReplayer, IdempotentConsumer, InMemoryEventBus
from softwareworkbench.runtime import AgentRuntime, Event, EventLog


class Provider:
    def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


def test_runtime_publishes_committed_events_and_replayer_recovers_state():
    bus = InMemoryEventBus()
    received = []
    bus.subscribe(received.append)
    runtime = AgentRuntime(Provider(), log=EventLog(), bus=bus)
    state = runtime.run("goal")
    recovered = ExecutionReplayer().replay(runtime.log.all())
    assert state.completed and recovered.completed
    assert recovered.facts == state.facts
    assert [event.event_id for event in received] == [event.event_id for event in runtime.log.all()]


def test_duplicate_delivery_is_applied_once():
    applied = []
    consumer = IdempotentConsumer("projection", applied.append)
    event = AgentRuntime(Provider()).log.append(Event("x", {}))
    consumer(event)
    consumer(event)
    assert applied == [event]

