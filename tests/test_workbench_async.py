import asyncio

from softwareworkbench.workbench import SoftwareWorkbench


class Provider:
    async def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


def test_workbench_exposes_async_execution():
    state = asyncio.run(SoftwareWorkbench(Provider()).run_async("goal"))
    assert state.completed


def test_workbench_replays_events_to_async_consumers():
    async def run():
        workbench = SoftwareWorkbench(Provider())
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
