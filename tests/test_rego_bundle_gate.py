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


def test_rego_bundle_directory_digest_is_order_independent_and_detects_changes(tmp_path):
    bundle = tmp_path / "bundle"
    (bundle / "nested").mkdir(parents=True)
    (bundle / "z.rego").write_text("package z\n", encoding="utf-8")
    (bundle / "nested" / "a.json").write_text('{"version":1}\n', encoding="utf-8")
    digest = RegoBundle(bundle).digest()
    assert digest == RegoBundle(bundle).digest()
    (bundle / "nested" / "a.json").write_text('{"version":2}\n', encoding="utf-8")
    assert RegoBundle(bundle).digest() != digest


def test_default_rego_policy_declares_backward_compatible_attempt_default():
    from pathlib import Path
    policy = (Path(__file__).parents[1] / "policies" / "default.rego").read_text(encoding="utf-8")
    assert 'object.get(input, "max_attempts", 3)' in policy
