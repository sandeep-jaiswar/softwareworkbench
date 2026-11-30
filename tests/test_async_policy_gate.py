import asyncio
import pytest

from softwareworkbench.async_runtime import AsyncAgentRuntime
from softwareworkbench.runtime import Decision


class Provider:
    async def implement(self, decision):
        return {}


class Engine:
    async def decide(self, state):
        return Decision("finish", {}, "done", "rego-v2")


def test_async_runtime_can_fail_closed_on_policy_drift():
    with pytest.raises(ValueError, match="policy version"):
        asyncio.run(AsyncAgentRuntime(Provider(), engine=Engine(), policy_version="rego-v1",
                                      enforce_policy_version=True).run("goal"))
