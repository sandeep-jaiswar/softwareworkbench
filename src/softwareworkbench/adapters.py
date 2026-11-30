"""Optional framework adapters.

These wrappers do not import LangChain or LangGraph. They accept the small
``invoke`` protocol exposed by both ecosystems and normalize the result into the
SoftwareWorkbench provider contract.
"""

from __future__ import annotations

from typing import Any, Callable
import inspect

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


class AsyncRunnableProvider:
    """Adapt an object with ``ainvoke`` to the async implementation boundary."""

    def __init__(self, runnable: Any, *, output_key: str = "result") -> None:
        self.runnable = runnable
        self.output_key = output_key

    async def implement(self, decision: Decision) -> dict[str, Any]:
        method = getattr(self.runnable, "ainvoke", None) or getattr(self.runnable, "invoke", None)
        if method is None:
            raise TypeError("runnable must provide ainvoke or invoke")
        output = method({"action": decision.action, "arguments": decision.arguments})
        if inspect.isawaitable(output):
            output = await output
        self.last_usage = getattr(self.runnable, "last_usage", None)
        if isinstance(output, dict):
            return output
        return {self.output_key: output}


class AsyncLangChainRunnableProvider(AsyncRunnableProvider):
    """Named adapter for an async LangChain Runnable."""


class AsyncLangGraphProvider(AsyncRunnableProvider):
    """Named adapter for an async compiled LangGraph graph."""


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


class AsyncLangChainDecisionEngine:
    """Adapt a LangChain Runnable with ``ainvoke`` to async decisions."""

    def __init__(self, runnable: Any) -> None:
        self.runnable = runnable

    async def decide(self, state: ExecutionState) -> Decision:
        method = getattr(self.runnable, "ainvoke", None) or getattr(self.runnable, "invoke", None)
        if method is None:
            raise TypeError("runnable must provide ainvoke or invoke")
        output = method({"goal": state.goal, "facts": state.facts,
                         "attempts": state.attempts, "completed": state.completed})
        if inspect.isawaitable(output):
            output = await output
        if isinstance(output, dict) and isinstance(output.get("decision"), dict):
            output = output["decision"]
        if not isinstance(output, dict):
            raise ValueError("LangChain decision output must be an object")
        return decision_from_result(output)


class AsyncLangGraphDecisionEngine(AsyncLangChainDecisionEngine):
    """Adapt a compiled LangGraph graph with ``ainvoke`` to async decisions."""


class CallableProvider:
    def __init__(self, implementation: Callable[[Decision], dict[str, Any]]) -> None:
        self.implementation = implementation

    def implement(self, decision: Decision) -> dict[str, Any]:
        return self.implementation(decision)

