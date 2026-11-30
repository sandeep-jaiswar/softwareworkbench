import asyncio

from softwareworkbench.workbench import SoftwareWorkbench


class Provider:
    async def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


def test_workbench_exposes_async_execution():
    state = asyncio.run(SoftwareWorkbench(Provider()).run_async("goal"))
    assert state.completed
