"""Explicit, bounded self-healing decisions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


KNOWN_REPAIRS = frozenset({"retry", "reduce_context", "switch_provider", "stop"})


@dataclass(frozen=True)
class FailureInfo:
    """Stable, redacted failure metadata shared by runtime and async runtime."""

    code: str
    retryable: bool
    repair: str


def classify_failure(error: BaseException) -> FailureInfo:
    """Classify boundary failures without exposing exception text to the agent."""
    preserved = getattr(error, "failure_info", None)
    if isinstance(preserved, FailureInfo):
        return preserved
    name = type(error).__name__
    if isinstance(error, PermissionError):
        return FailureInfo("permission_denied", False, "stop")
    if isinstance(error, (TypeError, ValueError)):
        return FailureInfo(f"{name.lower()}_validation", True, "reduce_context")
    if name in {"TokenBudgetExceeded", "ContextLimitError"}:
        return FailureInfo("budget_exceeded", True, "reduce_context")
    if isinstance(error, (TimeoutError, ConnectionError, OSError)):
        return FailureInfo(f"{name.lower()}_transient", True, "retry")
    return FailureInfo(f"{name.lower()}_failure", True, "retry")


@dataclass(frozen=True)
class RepairAction:
    name: str
    attempt: int
    reason: str


class SelfHealer:
    def __init__(self, max_attempts: int = 3) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.max_attempts = max_attempts

    def plan(self, error_type: str, attempt: int) -> RepairAction:
        if attempt >= self.max_attempts:
            return RepairAction("stop", attempt, "attempt-limit")
        if error_type in {"TimeoutError", "ConnectionError"}:
            return RepairAction("retry", attempt, error_type)
        if error_type in {"ValueError", "TypeError", "TokenBudgetExceeded"}:
            return RepairAction("reduce_context", attempt, error_type)
        return RepairAction("switch_provider", attempt, error_type)

    @staticmethod
    def validate(action: RepairAction) -> RepairAction:
        if action.name not in KNOWN_REPAIRS:
            raise ValueError(f"unknown repair action: {action.name}")
        return action

    @staticmethod
    def apply(action: RepairAction, facts: dict[str, Any]) -> dict[str, Any]:
        """Apply the only stateful built-in repair with deterministic bounds."""
        if action.name != "reduce_context" or "context" not in facts:
            return facts
        context = facts["context"]
        if isinstance(context, str):
            facts["context"] = context[:max(1, len(context) // 2)]
        elif isinstance(context, list):
            facts["context"] = context[:max(1, len(context) // 2)]
        return facts

