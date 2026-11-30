import asyncio

from softwareworkbench.async_runtime import AsyncAgentRuntime
from softwareworkbench.events import AsyncInMemoryEventBus, ExecutionReplayer


class Provider:
    async def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


class Engine:
    async def decide(self, state):
        from softwareworkbench.runtime import Decision
        if not state.facts:
            return Decision("inspect", {"goal": state.goal}, "Facts are required.", "rego-v1")
        return Decision("implement", {"facts": state.facts}, "Facts are available.", "rego-v1")


def test_async_runtime_replays_with_same_event_contract():
    async def run():
        bus = AsyncInMemoryEventBus()
        events = []
        bus.subscribe(lambda event: events.append(event))
        runtime = AsyncAgentRuntime(Provider(), engine=Engine(), bus=bus)
        state = await runtime.run("goal")
        recovered = ExecutionReplayer().replay(runtime.log.all())
        return state, recovered, events

    state, recovered, events = asyncio.run(run())
    assert state.completed and recovered.completed
    assert recovered.facts == state.facts
    assert [event.kind for event in events] == [
        "run.started", "decision.made", "effect.succeeded", "decision.made",
        "effect.succeeded", "run.completed",
    ]
