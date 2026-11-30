"""Explicit, bounded self-healing decisions."""

from __future__ import annotations

from dataclasses import dataclass


KNOWN_REPAIRS = frozenset({"retry", "reduce_context", "switch_provider", "stop"})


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
        if error_type in {"ValueError", "TypeError"}:
            return RepairAction("reduce_context", attempt, error_type)
        return RepairAction("switch_provider", attempt, error_type)

    @staticmethod
    def validate(action: RepairAction) -> RepairAction:
        if action.name not in KNOWN_REPAIRS:
            raise ValueError(f"unknown repair action: {action.name}")
        return action

