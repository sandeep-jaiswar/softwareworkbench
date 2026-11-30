"""Deterministic inspection of an execution event stream."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .runtime import Event


@dataclass(frozen=True)
class RunReport:
    goal: str
    run_id: str
    model: str
    policy_version: str
    decisions: tuple[str, ...]
    repairs: tuple[str, ...]
    effects_succeeded: int
    effects_failed: int
    completed: bool
    attempts: int


class RunInspector:
    def inspect(self, events: Iterable[Event], *, run_id: str | None = None) -> RunReport:
        source = tuple(events)
        if run_id is None:
            starts = [event for event in source if event.kind == "run.started"]
            if not starts:
                raise ValueError("event stream does not contain run.started")
            run_id = starts[-1].payload["run_id"]
        source = tuple(event for event in source if event.payload.get("run_id") == run_id)
        started = None
        decisions: list[str] = []
        repairs: list[str] = []
        succeeded = failed = 0
        completed = False
        attempts = 0
        for event in source:
            if event.kind == "run.started":
                started = event.payload
            elif event.kind == "decision.made":
                decisions.append(event.payload["decision"]["action"])
            elif event.kind == "run.repair_requested":
                repairs.append(event.payload.get("action", "retry"))
            elif event.kind == "effect.succeeded":
                succeeded += 1
            elif event.kind == "effect.failed":
                failed += 1
            elif event.kind == "run.completed":
                completed = bool(event.payload["completed"])
                attempts = int(event.payload["attempts"])
        if started is None:
            raise ValueError("event stream does not contain run.started")
        manifest = started.get("manifest", {})
        return RunReport(started["goal"], started["run_id"], manifest.get("model", ""),
                         manifest.get("policy_version", ""), tuple(decisions), tuple(repairs),
                         succeeded, failed, completed, attempts)

