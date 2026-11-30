"""Provider-neutral, replayable agent runtime.

The core intentionally uses only the Python standard library. A production adapter
may wrap LangChain/LangGraph, but it must preserve these boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from copy import deepcopy
from typing import Any, Callable, Protocol


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class Event:
    kind: str
    payload: dict[str, Any]
    sequence: int = 0
    event_id: str = ""

    def seal(self, sequence: int) -> "Event":
        payload = deepcopy(self.payload)
        body = {"kind": self.kind, "payload": payload, "sequence": sequence}
        digest = sha256(canonical(body).encode()).hexdigest()
        return Event(self.kind, payload, sequence, digest)


class EventLog:
    """Append-only in-memory log. Replace with a durable outbox/event store later."""

    def __init__(self) -> None:
        self._events: list[Event] = []

    def append(self, event: Event) -> Event:
        sealed = event.seal(len(self._events) + 1)
        self._events.append(sealed)
        return sealed

    def all(self) -> tuple[Event, ...]:
        return tuple(self._events)


@dataclass
class ExecutionState:
    goal: str
    facts: dict[str, Any] = field(default_factory=dict)
    attempts: int = 0
    completed: bool = False


@dataclass(frozen=True)
class Decision:
    action: str
    arguments: dict[str, Any]
    rationale: str
    policy_version: str = "rego-v1"


ALLOWED_ACTIONS = frozenset({"inspect", "implement", "repair", "finish"})


def validate_decision(decision: Decision) -> Decision:
    """Reject malformed or model-produced decisions before they enter state."""
    if decision.action not in ALLOWED_ACTIONS:
        raise ValueError(f"unsupported action: {decision.action}")
    if not isinstance(decision.arguments, dict):
        raise TypeError("decision arguments must be an object")
    if not decision.rationale.strip():
        raise ValueError("decision rationale must not be empty")
    if not decision.policy_version.strip():
        raise ValueError("decision policy version must not be empty")
    canonical(decision.arguments)
    return decision


class ImplementationProvider(Protocol):
    def implement(self, decision: Decision) -> dict[str, Any]: ...


class DecisionEngine(Protocol):
    def decide(self, state: ExecutionState) -> Decision: ...


class AgentRuntime:
    def __init__(self, provider: ImplementationProvider, *, log: EventLog | None = None,
                 decide: Callable[[ExecutionState], Decision] | None = None,
                 engine: DecisionEngine | None = None) -> None:
        self.provider = provider
        self.log = log or EventLog()
        if decide is not None and engine is not None:
            raise ValueError("provide decide or engine, not both")
        if engine is None:
            from .rego import RegoFixtureEngine
            engine = RegoFixtureEngine()
        self._decide = decide or engine.decide

    def run(self, goal: str, *, initial_facts: dict[str, Any] | None = None) -> ExecutionState:
        state = ExecutionState(goal, dict(initial_facts or {}))
        self.log.append(Event("run.started", {"goal": goal}))
        while not state.completed and state.attempts < 3:
            decision = validate_decision(self._decide(state))
            self.log.append(Event("decision.made", {"decision": decision.__dict__}))
            if decision.action == "finish":
                state.completed = True
                break
            if decision.action == "repair":
                self.log.append(Event("run.repair_requested", decision.arguments))
                state.attempts += 1
                continue
            try:
                result = self.provider.implement(decision)
                if not isinstance(result, dict):
                    raise TypeError("provider result must be an object")
                canonical(result)
                self.log.append(Event("effect.succeeded", {"action": decision.action, "result": result}))
                state.facts.update(result)
                state.attempts = 0
                if decision.action == "implement":
                    state.completed = True
            except Exception as exc:  # boundary: failure becomes data, then bounded repair
                state.attempts += 1
                self.log.append(Event("effect.failed", {"action": decision.action, "error": type(exc).__name__}))
                self.log.append(Event("run.repair_requested", {
                    "attempt": state.attempts,
                    "reason": type(exc).__name__,
                }))
        self.log.append(Event("run.completed", {"completed": state.completed, "attempts": state.attempts}))
        return state

