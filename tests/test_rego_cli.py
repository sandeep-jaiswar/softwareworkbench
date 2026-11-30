import json

from softwareworkbench.rego import OpaCliDecisionEngine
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
