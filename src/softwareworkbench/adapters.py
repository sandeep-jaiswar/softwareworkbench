"""Optional framework adapters.

These wrappers do not import LangChain or LangGraph. They accept the small
``invoke`` protocol exposed by both ecosystems and normalize the result into the
SoftwareWorkbench provider contract.
"""

from __future__ import annotations

from typing import Any, Callable

from .runtime import Decision


class RunnableProvider:
    """Adapt an object with ``invoke(input)`` to an implementation provider."""

    def __init__(self, runnable: Any, *, output_key: str = "result") -> None:
        self.runnable = runnable
        self.output_key = output_key

    def implement(self, decision: Decision) -> dict[str, Any]:
        output = self.runnable.invoke({"action": decision.action, "arguments": decision.arguments})
        if isinstance(output, dict):
            return output
        return {self.output_key: output}


class LangChainRunnableProvider(RunnableProvider):
    """Named adapter for a LangChain Runnable with the standard ``invoke`` API."""


class LangGraphProvider(RunnableProvider):
    """Adapter for a compiled LangGraph graph with the standard ``invoke`` API."""


class CallableProvider:
    def __init__(self, implementation: Callable[[Decision], dict[str, Any]]) -> None:
        self.implementation = implementation

    def implement(self, decision: Decision) -> dict[str, Any]:
        return self.implementation(decision)

