"""Deterministic inspection of an execution event stream."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .runtime import Event


@dataclass(frozen=True)
class DecisionTrace:
    action: str
    rationale: str
    policy_version: str


@dataclass(frozen=True)
class RunReport:
    goal: str
    run_id: str
    model: str
    policy_version: str
    decisions: tuple[str, ...]
    decision_traces: tuple[DecisionTrace, ...]
    repairs: tuple[str, ...]
    effects_succeeded: int
    effects_failed: int
    completed: bool
    attempts: int
    input_tokens: int = 0
    output_tokens: int = 0
    usage_estimated: bool = True
    decision_failures: int = 0
    decision_rejections: int = 0
    providers: tuple[str, ...] = ()
    facts: dict[str, object] = field(default_factory=dict)
    max_attempts: int = 3


class RunInspector:
    def inspect(self, events: Iterable[Event], *, run_id: str | None = None) -> RunReport:
        from .events import ExecutionReplayer

        source = ExecutionReplayer.verify(tuple(events))
        if run_id is None:
            starts = [event for event in source if event.kind == "run.started"]
            if not starts:
                raise ValueError("event stream does not contain run.started")
            run_id = starts[-1].payload["run_id"]
        source = tuple(event for event in source if event.payload.get("run_id") == run_id)
        started = None
        decisions: list[str] = []
        traces: list[DecisionTrace] = []
        repairs: list[str] = []
        succeeded = failed = decision_failures = decision_rejections = 0
        completed = False
        attempts = 0
        input_tokens = output_tokens = 0
        usage_estimated = True
        providers: list[str] = []
        facts: dict[str, object] = {}
        for event in source:
            if event.kind == "run.started":
                started = event.payload
            elif event.kind == "decision.made":
                decision = event.payload["decision"]
                decisions.append(decision["action"])
                traces.append(DecisionTrace(decision["action"], decision["rationale"], decision["policy_version"]))
            elif event.kind == "run.repair_requested":
                repairs.append(event.payload.get("action", "retry"))
            elif event.kind == "effect.succeeded":
                succeeded += 1
                result = event.payload.get("result", {})
                if isinstance(result, dict):
                    facts.update(result)
                provider = event.payload.get("provider")
                if provider and provider not in providers:
                    providers.append(provider)
                usage = event.payload.get("usage", {})
                input_tokens += int(usage.get("input_tokens", 0))
                output_tokens += int(usage.get("output_tokens", 0))
                usage_estimated = usage_estimated and bool(usage.get("estimated", True))
            elif event.kind == "effect.failed":
                failed += 1
                provider = event.payload.get("provider")
                if provider and provider not in providers:
                    providers.append(provider)
            elif event.kind == "decision.failed":
                decision_failures += 1
            elif event.kind == "decision.rejected":
                decision_rejections += 1
            elif event.kind == "run.completed":
                completed = bool(event.payload["completed"])
                attempts = int(event.payload["attempts"])
        if started is None:
            raise ValueError("event stream does not contain run.started")
        manifest = started.get("manifest", {})
        return RunReport(started["goal"], started["run_id"], manifest.get("model", ""),
                         manifest.get("policy_version", ""), tuple(decisions), tuple(traces), tuple(repairs),
                         succeeded, failed, completed, attempts, input_tokens, output_tokens, usage_estimated,
                         decision_failures, decision_rejections, tuple(providers), facts,
                         int(manifest.get("max_attempts", 3)))

