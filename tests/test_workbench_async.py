import asyncio

from softwareworkbench.workbench import SoftwareWorkbench
from softwareworkbench.tools import ToolSpec
from softwareworkbench.storage import JsonlEventLog


class Provider:
    async def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


def test_workbench_exposes_async_execution():
    state = asyncio.run(SoftwareWorkbench(Provider()).run_async("goal"))
    assert state.completed


def test_workbench_replays_events_to_async_consumers():
    async def run():
        workbench = SoftwareWorkbench(Provider(), allowed_tools=("odrl.authorize",))
        await workbench.run_async("goal")
        received = []
        workbench.bus.subscribe(lambda event: received.append(event))
        count = await workbench.replay_events_async()
        return count, received, workbench.log.all()

    count, received, events = asyncio.run(run())
    assert count == len(events)
    assert received == list(events)


def test_workbench_async_run_awaits_async_bus_consumers():
    async def run():
        workbench = SoftwareWorkbench(Provider())
        received = []

        async def consumer(event):
            received.append(event.kind)

        workbench.bus.subscribe(consumer)
        await workbench.run_async("goal")
        return received

    received = asyncio.run(run())
    assert received[-1] == "run.completed"


def test_workbench_calls_async_tools_without_blocking():
    async def run():
        workbench = SoftwareWorkbench(Provider(), allowed_tools=("echo",))
        events = []

        async def consume(event):
            events.append(event.kind)

        workbench.bus.subscribe(consume)

        async def echo(_):
            return "ok"

        from softwareworkbench.tools import ToolSpec
        workbench.register_tool(ToolSpec("echo", "Echo", {
            "type": "object", "properties": {}, "required": []
        }, echo))
        return await workbench.call_tool_async("echo", {}), events

    result, events = asyncio.run(run())
    assert result.as_dict() == {"name": "echo", "ok": True, "output": "ok"}
    assert events == ["tool.called", "tool.succeeded"]


def test_workbench_async_tool_events_offload_durable_commits(tmp_path):
    async def run():
        workbench = SoftwareWorkbench(
            Provider(), allowed_tools=("echo",),
            log=JsonlEventLog(tmp_path / "events.jsonl"),
        )
        from softwareworkbench.tools import ToolSpec
        workbench.register_tool(ToolSpec("echo", "Echo", {
            "type": "object", "properties": {}, "required": []
        }, lambda _: "ok"))
        return await workbench.call_tool_async("echo", {})

    assert asyncio.run(run()).ok


def test_workbench_async_semantic_tools_await_lifecycle_consumers():
    async def run():
        workbench = SoftwareWorkbench(Provider(), allowed_tools=("odrl.authorize",))
        events = []

        async def consume(event):
            events.append(event.kind)

        workbench.bus.subscribe(consume)
        result = await workbench.call_semantic_tool_async("odrl.authorize", {
            "request": {"action": "read"},
            "policy": {"permission": [{"action": "read"}]},
        })
        return result, events

    result, events = asyncio.run(run())
    assert result is True
    assert events == ["tool.called", "tool.succeeded"]


def test_sync_semantic_facade_schedules_commits_inside_active_loop():
    async def run():
        workbench = SoftwareWorkbench(Provider(), allowed_tools=("odrl.authorize",))
        result = workbench.call_semantic_tool("odrl.authorize", {
            "request": {"action": "read"},
            "policy": {"permission": [{"action": "read"}]},
        })
        while len(workbench.log.all()) < 2:
            await asyncio.sleep(0)
        return result, [event.kind for event in workbench.log.all()]

    result, kinds = asyncio.run(run())
    assert result is True
    assert kinds == ["tool.called", "tool.succeeded"]


def test_workbench_async_can_enforce_provider_result_contract():
    import asyncio
    from softwareworkbench.verification import ResultVerifier
    from softwareworkbench.workbench import SoftwareWorkbench

    class Provider:
        def implement(self, decision):
            return {"unexpected": True}

    async def run():
        workbench = SoftwareWorkbench(Provider(), result_verifier=ResultVerifier({"answer": str}))
        state = await workbench.run_async("goal")
        return state, workbench.log.all()

    state, events = asyncio.run(run())
    assert not state.completed
    assert [event.kind for event in events].count("effect.failed") == 3


def test_workbench_async_promotes_langgraph_decision_adapter():
    class Graph:
        async def ainvoke(self, state):
            return {"decision": {"action": "finish", "arguments": {},
                                  "rationale": "Async graph completed.",
                                  "policy_version": "rego-v1"}}

    async def run():
        workbench = SoftwareWorkbench.from_langgraph(Provider(), Graph())
        return await workbench.run_async("goal")

    assert asyncio.run(run()).completed


def test_workbench_async_selects_context_before_manifest_creation():
    from softwareworkbench.controls import ContextItem, TokenBudget

    async def run():
        workbench = SoftwareWorkbench(Provider(), token_budget=TokenBudget(3, 10))
        return await workbench.run_async("goal", context_items=(
            ContextItem("low", "low priority", 0),
            ContextItem("high", "high", 10),
        ))

    state = asyncio.run(run())
    assert state.facts["context"][0]["key"] == "high"


def test_async_learning_approval_publishes_lifecycle_event(tmp_path):
    from softwareworkbench.learning import LearningProposalStore

    class SyncProvider:
        def implement(self, decision):
            return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}

    class Optimizer:
        def compile(self, program, trainset):
            return {"program": program, "examples": len(trainset)}

    async def run():
        workbench = SoftwareWorkbench(SyncProvider())
        workbench.run("goal")
        store = LearningProposalStore(tmp_path / "proposals.jsonl")
        proposal = await workbench.propose_learning_async(
            Optimizer(), "program", lambda _: 0.9, store=store)
        approved = await workbench.approve_learning_async(
            store, proposal.proposal_id, minimum_metric=0.9, require_evidence=True)
        return approved, [event.kind for event in workbench.log.all()]

    approved, kinds = asyncio.run(run())
    assert approved.status == "approved"
    assert kinds[-2:] == ["learning.proposed", "learning.approved"]


def test_overlapping_async_runs_keep_tool_events_correlated():
    async def run():
        gate = asyncio.Event()
        workbench = None

        class Provider:
            async def implement(self, decision):
                if decision.action == "inspect":
                    await gate.wait()
                    await workbench.call_tool_async("echo", {})
                    return {"facts": "seen"}
                return {"answer": "done"}

        workbench = SoftwareWorkbench(Provider(), allowed_tools=("echo",))
        workbench.register_tool(ToolSpec("echo", "Echo", {
            "type": "object", "properties": {}, "required": []
        }, lambda _: "ok"))
        first = asyncio.create_task(workbench.run_async("first"))
        second = asyncio.create_task(workbench.run_async("second"))
        while len([event for event in workbench.log.all() if event.kind == "decision.made"]) < 2:
            await asyncio.sleep(0)
        run_ids = {
            event.payload["run_id"] for event in workbench.log.all()
            if event.kind == "run.started"
        }
        gate.set()
        await asyncio.gather(first, second)
        tool_run_ids = {
            event.payload["run_id"] for event in workbench.log.all()
            if event.kind.startswith("tool.")
        }
        return run_ids, tool_run_ids

    run_ids, tool_run_ids = asyncio.run(run())
    assert len(run_ids) == 2
    assert tool_run_ids == run_ids
