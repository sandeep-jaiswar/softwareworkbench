"""Deterministic token, context, tool, and run-awareness controls."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from uuid import uuid4
from typing import Iterable


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def estimate_tokens(text: str) -> int:
    """Conservative, provider-neutral estimate used before a tokenizer is available."""
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


@dataclass(frozen=True)
class TokenBudget:
    input_tokens: int
    output_tokens: int

    def __post_init__(self) -> None:
        if self.input_tokens < 1 or self.output_tokens < 1:
            raise ValueError("token budgets must be positive")


@dataclass(frozen=True)
class ContextItem:
    key: str
    text: str
    priority: int = 0


class ContextSelector:
    def select(self, items: Iterable[ContextItem], budget: TokenBudget) -> tuple[ContextItem, ...]:
        selected: list[ContextItem] = []
        used = 0
        for item in sorted(items, key=lambda value: (-value.priority, value.key, value.text)):
            cost = estimate_tokens(item.text)
            if used + cost <= budget.input_tokens:
                selected.append(item)
                used += cost
        return tuple(selected)


class ToolPolicy:
    def __init__(self, allowed: Iterable[str] = ()) -> None:
        self.allowed = frozenset(allowed)

    def authorize(self, tool_name: str) -> None:
        if tool_name not in self.allowed:
            raise PermissionError(f"tool is not authorized: {tool_name}")


@dataclass(frozen=True)
class RunManifest:
    run_id: str
    run_fingerprint: str
    goal: str
    policy_version: str
    model: str
    budget: TokenBudget
    max_attempts: int
    tools: tuple[str, ...]
    input_hash: str

    @classmethod
    def create(cls, goal: str, *, policy_version: str, model: str,
               budget: TokenBudget, tools: Iterable[str] = (), inputs: object | None = None,
               max_attempts: int = 3) -> "RunManifest":
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        normalized_tools = tuple(sorted(set(tools)))
        input_hash = sha256(canonical(inputs if inputs is not None else {}).encode()).hexdigest()
        identity = canonical({"goal": goal, "policy_version": policy_version,
                              "model": model, "input_tokens": budget.input_tokens,
                              "output_tokens": budget.output_tokens, "tools": normalized_tools,
                              "input_hash": input_hash, "max_attempts": max_attempts})
        run_fingerprint = sha256(identity.encode()).hexdigest()
        # The execution identity must be unique even when the same deterministic
        # workload is run repeatedly. The fingerprint remains stable for caching,
        # comparison, and reproducibility analysis.
        run_id = uuid4().hex
        return cls(run_id, run_fingerprint, goal, policy_version, model, budget,
                   max_attempts, normalized_tools, input_hash)

