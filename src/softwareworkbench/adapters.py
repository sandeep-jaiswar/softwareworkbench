"""Optional framework adapters.

These wrappers do not import LangChain or LangGraph. They accept the small
``invoke`` protocol exposed by both ecosystems and normalize the result into the
SoftwareWorkbench provider contract.
"""

from __future__ import annotations

from typing import Any, Callable

from .runtime import Decision, ExecutionState
from .rego import decision_from_result


class RunnableProvider:
    """Adapt an object with ``invoke(input)`` to an implementation provider."""

    def __init__(self, runnable: Any, *, output_key: str = "result") -> None:
        self.runnable = runnable
        self.output_key = output_key

    def implement(self, decision: Decision) -> dict[str, Any]:
        output = self.runnable.invoke({"action": decision.action, "arguments": decision.arguments})
        self.last_usage = getattr(self.runnable, "last_usage", None)
        if isinstance(output, dict):
            return output
        return {self.output_key: output}


class LangChainRunnableProvider(RunnableProvider):
    """Named adapter for a LangChain Runnable with the standard ``invoke`` API."""


class LangChainDecisionEngine:
    """Adapt a LangChain Runnable to the typed decision-engine boundary."""

    def __init__(self, runnable: Any) -> None:
        self.runnable = runnable

    def decide(self, state: ExecutionState) -> Decision:
        output = self.runnable.invoke({"goal": state.goal, "facts": state.facts,
                                       "attempts": state.attempts, "completed": state.completed})
        if isinstance(output, dict) and isinstance(output.get("decision"), dict):
            output = output["decision"]
        if not isinstance(output, dict):
            raise ValueError("LangChain decision output must be an object")
        return decision_from_result(output)


class LangGraphProvider(RunnableProvider):
    """Adapter for a compiled LangGraph graph with the standard ``invoke`` API."""


class LangGraphDecisionEngine:
    """Adapt a compiled LangGraph graph to the deterministic decision boundary."""

    def __init__(self, graph: Any) -> None:
        self.graph = graph

    def decide(self, state: ExecutionState) -> Decision:
        output = self.graph.invoke({"goal": state.goal, "facts": state.facts,
                                    "attempts": state.attempts, "completed": state.completed})
        if isinstance(output, dict) and isinstance(output.get("decision"), dict):
            output = output["decision"]
        if not isinstance(output, dict):
            raise ValueError("LangGraph decision output must be an object")
        return decision_from_result(output)


class CallableProvider:
    def __init__(self, implementation: Callable[[Decision], dict[str, Any]]) -> None:
        self.implementation = implementation

    def implement(self, decision: Decision) -> dict[str, Any]:
        return self.implementation(decision)

