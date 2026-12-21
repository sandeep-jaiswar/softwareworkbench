import asyncio
import pytest

from softwareworkbench.async_runtime import AsyncAgentRuntime
from softwareworkbench.controls import TokenBudget
from softwareworkbench.events import AsyncInMemoryEventBus, ExecutionReplayer
from softwareworkbench.runtime import Decision
from softwareworkbench.usage import Usage
from softwareworkbench.controls import ToolPolicy
from softwareworkbench.tools import ToolRegistry, ToolSpec


class Provider:
    async def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


class Engine:
    async def decide(self, state):
        if not state.facts:
            return Decision("inspect", {"goal": state.goal}, "Facts are required.", "rego-v1")
        return Decision("implement", {"facts": state.facts}, "Facts are available.", "rego-v1")


class UsageProvider(Provider):
    async def implement(self, decision):
        self.last_usage = Usage(3, 2, False)
        return await super().implement(decision)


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


def test_async_runtime_manifest_and_effect_include_controls_and_usage():
    async def run():
        provider = UsageProvider()
        runtime = AsyncAgentRuntime(provider, engine=Engine(), tools=("search", "echo"),
                                    token_budget=TokenBudget(20, 10))
        await runtime.run("goal")
        return runtime.log.all()

    events = asyncio.run(run())
    assert events[0].payload["manifest"]["tools"] == ["echo", "search"]
    assert events[2].payload["usage"] == {"input_tokens": 3, "output_tokens": 2, "estimated": False}


def test_async_runtime_accepts_injected_decision_callable():
    async def decide(state):
        return Decision("implement", {"goal": state.goal}, "Test decision.", "rego-v1")

    class DirectProvider:
        async def implement(self, decision):
            return {"answer": decision.arguments["goal"]}

    state = asyncio.run(AsyncAgentRuntime(DirectProvider(), decide=decide).run("goal"))
    assert state.facts == {"answer": "goal"}


def test_async_runtime_offloads_synchronous_provider():
    class SyncProvider:
        def implement(self, decision):
            return {"answer": "done"}

    state = asyncio.run(AsyncAgentRuntime(SyncProvider()).run("goal"))
    assert state.completed


def test_async_runtime_offloads_durable_event_commits(tmp_path):
    from softwareworkbench.storage import JsonlEventLog

    async def run():
        runtime = AsyncAgentRuntime(Provider(), log=JsonlEventLog(tmp_path / "events.jsonl"))
        return await runtime.run("goal")

    assert asyncio.run(run()).completed


def test_async_runtime_awaits_awaitable_returned_by_sync_adapter():
    class HybridProvider:
        def implement(self, decision):
            async def result():
                return {"answer": "done"}
            return result()

    state = asyncio.run(AsyncAgentRuntime(HybridProvider()).run("goal"))
    assert state.completed


def test_async_runtime_profiles_meaningful_phases_without_changing_async_flow():
    class Profiler:
        enabled = True

        def __init__(self):
            self.samples = []

        def record_phase(self, phase, duration_ms):
            self.samples.append((phase, duration_ms))

    async def run():
        profiler = Profiler()
        runtime = AsyncAgentRuntime(Provider(), engine=Engine(), profiler=profiler)
        state = await runtime.run("goal")
        return state, profiler.samples

    state, samples = asyncio.run(run())
    assert state.completed
    assert {phase for phase, duration_ms in samples} >= {
        "decision", "provider_effect", "event_append", "total_run",
    }
    assert all(duration_ms >= 0 for _, duration_ms in samples)


def test_async_runtime_disabled_or_missing_profiler_is_a_noop():
    class DisabledProfiler:
        enabled = False

        def record_phase(self, *_):
            raise AssertionError("disabled profiler should not be called")

    async def run():
        disabled = await AsyncAgentRuntime(Provider(), engine=Engine(),
                                           profiler=DisabledProfiler()).run("goal")
        absent = await AsyncAgentRuntime(Provider(), engine=Engine()).run("goal")
        return disabled, absent

    disabled, absent = asyncio.run(run())
    assert disabled.completed and absent.completed


def test_async_runtime_uses_builtin_profiler_context_api():
    from softwareworkbench.profiling import Profiler

    profiler = Profiler(enabled=True)
    runtime = AsyncAgentRuntime(Provider(), engine=Engine(), profiler=profiler)
    state = asyncio.run(runtime.run("goal"))

    assert state.completed
    phases = {phase.name for phase in profiler.report().runs[0].phases}
    assert {"decision", "provider_effect", "event_append", "total_run"} <= phases
    assert profiler.report().runs[0].run_id == runtime._run_id


def test_async_runtime_tool_decision_awaits_registered_executor():
    calls = []

    async def execute(name, arguments):
        calls.append((name, arguments))
        return type("ToolResult", (), {"ok": True, "output": {"value": 3}})()

    class Engine:
        async def decide(self, state):
            if "output" not in state.facts:
                return Decision("tool", {"name": "echo", "arguments": {"x": 1}}, "Use the tool.", "rego-v1")
            return Decision("finish", {}, "The tool completed.", "rego-v1")

    async def run():
        return await AsyncAgentRuntime(lambda _: {"unexpected": True}, engine=Engine(),
                                       tool_executor=execute).run("goal")

    state = asyncio.run(run())
    assert state.completed and state.facts["output"] == {"value": 3}
    assert calls == [("echo", {"x": 1})]


def test_async_tool_timeout_remains_retryable():
    calls = []
    tools = ToolRegistry(ToolPolicy(["probe"]))

    async def probe(_):
        calls.append(True)
        if len(calls) == 1:
            raise TimeoutError()
        return {"answer": "ok"}

    tools.register(ToolSpec("probe", "Probe", {
        "type": "object", "properties": {}, "required": []
    }, probe))

    class Engine:
        async def decide(self, state):
            if "output" not in state.facts:
                return Decision("tool", {"name": "probe", "arguments": {}}, "Probe.", "rego-v1")
            return Decision("finish", {}, "Done.", "rego-v1")

    async def run():
        runtime = AsyncAgentRuntime(lambda _: {}, engine=Engine(),
                                    tool_executor=tools.call_tool_async)
        state = await runtime.run("goal")
        return state, runtime.log.all()

    state, events = asyncio.run(run())
    assert state.completed
    failure = next(event for event in events if event.kind == "effect.failed")
    assert failure.payload["error_code"] == "timeouterror_transient"
    assert failure.payload["retryable"] is True


def test_async_tool_permission_denial_stops_without_retry():
    tools = ToolRegistry(ToolPolicy([]))

    class Engine:
        async def decide(self, state):
            return Decision("tool", {"name": "probe", "arguments": {}}, "Probe.", "rego-v1")

    async def run():
        runtime = AsyncAgentRuntime(lambda _: {}, engine=Engine(),
                                    tool_executor=tools.call_tool_async)
        state = await runtime.run("goal")
        return state, runtime.log.all()

    state, events = asyncio.run(run())
    assert not state.completed
    failures = [event for event in events if event.kind == "effect.failed"]
    assert len(failures) == 1
    assert failures[0].payload["error_code"] == "permission_denied"


def test_async_runtime_rejects_both_decision_boundaries():
    with pytest.raises(ValueError):
        AsyncAgentRuntime(Provider(), engine=Engine(), decide=lambda _: None)


def test_async_decision_engine_failure_is_recorded_and_bounded():
    class BrokenEngine:
        async def decide(self, state):
            raise ConnectionError("OPA unavailable")

    async def run():
        runtime = AsyncAgentRuntime(Provider(), engine=BrokenEngine())
        state = await runtime.run("goal")
        return state, runtime.log.all()

    state, events = asyncio.run(run())
    assert not state.completed
    assert [event.kind for event in events].count("decision.failed") == 3
    assert events[-2].payload["action"] == "stop"
