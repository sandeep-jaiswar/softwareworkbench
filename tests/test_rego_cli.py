import json
import asyncio

from softwareworkbench.rego import (AsyncOpaCliDecisionEngine, OpaCliDecisionEngine,
                                    RegoFixtureEngine)
from softwareworkbench.runtime import ExecutionState


def test_opa_cli_adapter_passes_input_and_parses_eval_result():
    calls = []

    class Completed:
        stdout = json.dumps({"result": [{"expressions": [{"value": {
            "action": "inspect", "arguments": {"goal": "g"},
            "rationale": "Facts are required.", "policy_version": "rego-v1"}}]}]})

    def runner(command, **kwargs):
        calls.append((command, kwargs))
        return Completed()

    engine = OpaCliDecisionEngine("default.rego", runner=runner)
    decision = engine.decide(ExecutionState("g"))
    assert decision.action == "inspect"
    assert "--stdin-input" in calls[0][0]
    assert json.loads(calls[0][1]["input"])["goal"] == "g"
    assert json.loads(calls[0][1]["input"])["max_attempts"] == 3


def test_async_opa_cli_adapter_preserves_typed_decision():
    class Completed:
        stdout = json.dumps({"result": [{"expressions": [{"value": {
            "action": "finish", "arguments": {},
            "rationale": "Done.", "policy_version": "rego-v1"}}]}]})

    def runner(command, **kwargs):
        return Completed()

    async def run():
        return await AsyncOpaCliDecisionEngine("default.rego", runner=runner).decide(ExecutionState("g"))

    assert asyncio.run(run()).action == "finish"


def test_fixture_engine_uses_configured_attempt_bound():
    engine = RegoFixtureEngine(max_attempts=5)
    facts = {"observed": True}
    assert engine.decide(ExecutionState("g", facts, attempts=3)).action == "implement"
    assert engine.decide(ExecutionState("g", facts, attempts=5)).action == "repair"


def test_opa_cli_uses_engine_retry_bound_for_unmanaged_state():
    class Completed:
        stdout = json.dumps({"result": [{"expressions": [{"value": {
            "action": "finish", "arguments": {}, "rationale": "done",
            "policy_version": "rego-v1"}}]}]})

    captured = []
    engine = OpaCliDecisionEngine("policy.rego", max_attempts=7,
                                  runner=lambda command, **kwargs: (captured.append(kwargs) or Completed()))
    engine.decide(ExecutionState("goal"))
    assert json.loads(captured[0]["input"])["max_attempts"] == 7


def test_opa_adapter_rejects_malformed_decision_before_runtime():
    class Completed:
        stdout = json.dumps({"result": [{"expressions": [{"value": {
            "action": "unknown", "arguments": {}, "rationale": "bad",
            "policy_version": "rego-v1"}}]}]})

    engine = OpaCliDecisionEngine("policy.rego", runner=lambda command, **kwargs: Completed())
    import pytest
    with pytest.raises(ValueError, match="decision schema"):
        engine.decide(ExecutionState("goal"))
