import json

from softwareworkbench.bundle import RegoBundle
from softwareworkbench.rego import OpaCliDecisionEngine
from softwareworkbench.runtime import ExecutionState


def test_opa_cli_verifies_policy_bundle_before_evaluation(tmp_path):
    policy = tmp_path / "policy.rego"
    policy.write_text("package test\n", encoding="utf-8")
    digest = RegoBundle(policy).digest()

    class Completed:
        stdout = json.dumps({"result": [{"expressions": [{"value": {
            "action": "finish", "arguments": {}, "rationale": "done", "policy_version": "rego-v1"}}]}]})

    calls = []
    engine = OpaCliDecisionEngine(str(policy), expected_digest=digest,
                                  runner=lambda command, **kwargs: (calls.append(command) or Completed()))
    assert engine.decide(ExecutionState("goal")).action == "finish"
    policy.write_text("package changed\n", encoding="utf-8")
    try:
        engine.decide(ExecutionState("goal"))
    except ValueError as error:
        assert "integrity" in str(error)
    else:
        raise AssertionError("changed Rego bundle was accepted")
