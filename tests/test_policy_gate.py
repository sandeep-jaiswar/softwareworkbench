import pytest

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
