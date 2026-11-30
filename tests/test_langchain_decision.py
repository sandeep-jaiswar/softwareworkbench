from softwareworkbench.adapters import LangChainDecisionEngine
from softwareworkbench.runtime import ExecutionState


class Runnable:
    def invoke(self, state):
        return {"action": "finish", "arguments": {}, "rationale": "Done.", "policy_version": "rego-v1"}


def test_langchain_can_supply_typed_decisions():
    decision = LangChainDecisionEngine(Runnable()).decide(ExecutionState("goal"))
    assert decision.action == "finish"
