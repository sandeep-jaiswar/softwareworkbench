import asyncio
import pytest

from softwareworkbench.async_runtime import AsyncAgentRuntime
from softwareworkbench.runtime import AgentRuntime, Decision, ExecutionState, validate_decision


def test_policy_version_gate_rejects_unexpected_decision():
    with pytest.raises(ValueError, match="policy version"):
        validate_decision(Decision("finish", {}, "done", "rego-v2"), expected_policy_version="rego-v1")


def test_runtime_can_fail_closed_on_policy_version_drift():
    class Provider:
        def implement(self, decision):
            return {"answer": "never"}

    with pytest.raises(ValueError, match="policy version"):
        AgentRuntime(Provider(), decide=lambda _: Decision("finish", {}, "done", "rego-v2"),
                     policy_version="rego-v1", enforce_policy_version=True).run("goal")


def test_builtin_fixture_matches_strict_runtime_policy_version():
    class Provider:
        def implement(self, decision):
            return {"answer": "done"}

    assert AgentRuntime(Provider(), policy_version="rego-v2", enforce_policy_version=True).run("goal").completed


def test_async_builtin_fixture_matches_strict_runtime_policy_version():
    class Provider:
        async def implement(self, decision):
            return {"answer": "done"}

    async def run():
        return await AsyncAgentRuntime(Provider(), policy_version="rego-v2", enforce_policy_version=True).run("goal")

    assert asyncio.run(run()).completed
