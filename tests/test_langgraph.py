import asyncio

from softwareworkbench.adapters import AsyncLangGraphProvider, LangGraphDecisionEngine
from softwareworkbench.runtime import Decision, ExecutionState


class Graph:
    def invoke(self, state):
        assert state["goal"] == "goal"
        return {"decision": {"action": "inspect", "arguments": {"goal": "goal"},
                              "rationale": "Facts are required.", "policy_version": "rego-v1"}}


def test_langgraph_can_supply_typed_decisions():
    decision = LangGraphDecisionEngine(Graph()).decide(ExecutionState("goal"))
    assert decision.action == "inspect"
    assert decision.policy_version == "rego-v1"


def test_async_langgraph_provider_uses_ainvoke():
    class Graph:
        async def ainvoke(self, payload):
            return {"answer": payload["arguments"]["value"]}

    result = asyncio.run(AsyncLangGraphProvider(Graph()).implement(
        Decision("implement", {"value": "ok"}, "implement")))
    assert result == {"answer": "ok"}
