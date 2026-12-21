"""Opt-in, lightweight timing for software workbench runs.

The profiler deliberately has no dependencies on the runtime.  Callers can
create a :class:`Profiler`, wrap a run and its phases with context managers,
and later serialize a JSON-friendly :class:`ProfileReport`.
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from time import perf_counter_ns
from typing import Any, Iterator, Mapping
from uuid import uuid4


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_value(value: Any) -> Any:
    """Return a JSON-compatible value without making profiling fail."""
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return repr(value)
    return value


@dataclass(frozen=True)
class PhaseTiming:
    """One completed phase measurement."""

    name: str
    duration_ms: float
    metadata: Mapping[str, Any] = field(default_factory=dict)
    failed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "duration_ms": self.duration_ms,
            "metadata": {key: _json_value(value) for key, value in self.metadata.items()},
            "failed": self.failed,
        }


@dataclass
class ProfileRun:
    """The measurements and identity of one profiled run."""

    run_id: str
    started_at: str = field(default_factory=_utc_now)
    phases: list[PhaseTiming] = field(default_factory=list)
    ended_at: str | None = None
    _started_ns: int = field(default_factory=perf_counter_ns, repr=False)
    _ended_ns: int | None = field(default=None, repr=False)

    @property
    def duration_ms(self) -> float | None:
        if self._ended_ns is None:
            return None
        return (self._ended_ns - self._started_ns) / 1_000_000

    def add_phase(self, phase: PhaseTiming) -> None:
        self.phases.append(phase)

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "phases": [phase.as_dict() for phase in self.phases],
        }
        if self.ended_at is not None:
            result["ended_at"] = self.ended_at
        if self.duration_ms is not None:
            result["duration_ms"] = self.duration_ms
        return result


@dataclass(frozen=True)
class PhaseSummary:
    """Aggregated timing statistics for a named phase."""

    name: str
    count: int
    total_ms: float
    average_ms: float
    min_ms: float
    max_ms: float
    failures: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "count": self.count,
            "total_ms": self.total_ms,
            "average_ms": self.average_ms,
            "min_ms": self.min_ms,
            "max_ms": self.max_ms,
            "failures": self.failures,
        }


@dataclass(frozen=True)
class ProfileReport:
    """A JSON-friendly snapshot of completed runs and aggregate timings."""

    runs: tuple[ProfileRun, ...]
    generated_at: str = field(default_factory=_utc_now)

    @property
    def phase_summaries(self) -> tuple[PhaseSummary, ...]:
        measurements: dict[str, list[PhaseTiming]] = defaultdict(list)
        for run in self.runs:
            for phase in run.phases:
                measurements[phase.name].append(phase)
        return tuple(
            PhaseSummary(
                name=name,
                count=len(values),
                total_ms=sum(value.duration_ms for value in values),
                average_ms=sum(value.duration_ms for value in values) / len(values),
                min_ms=min(value.duration_ms for value in values),
                max_ms=max(value.duration_ms for value in values),
                failures=sum(value.failed for value in values),
            )
            for name, values in sorted(measurements.items())
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "run_count": len(self.runs),
            "runs": [run.as_dict() for run in self.runs],
            "phases": [summary.as_dict() for summary in self.phase_summaries],
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, sort_keys=True)

    def write_json(self, path: str | Path, *, indent: int | None = 2) -> None:
        Path(path).write_text(self.to_json(indent=indent) + "\n", encoding="utf-8")


class Profiler:
    """Collect phase timings when enabled.

    ``Profiler()`` is disabled and its context managers are no-ops.  This
    makes instrumentation safe to leave in application code while allowing
    profiling to be enabled explicitly with ``Profiler(enabled=True)``.
    """

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled
        self._runs: list[ProfileRun] = []
        self._active_run: ContextVar[ProfileRun | None] = ContextVar(
            "softwareworkbench_profile_run", default=None
        )

    @contextmanager
    def run(self, run_id: str | None = None) -> Iterator[ProfileRun | None]:
        """Profile one run and make it the active run for nested phases."""
        if not self.enabled:
            yield None
            return
        profile_run = ProfileRun(run_id or str(uuid4()))
        self._runs.append(profile_run)
        token = self._active_run.set(profile_run)
        try:
            yield profile_run
        finally:
            profile_run._ended_ns = perf_counter_ns()
            profile_run.ended_at = _utc_now()
            self._active_run.reset(token)

    @contextmanager
    def phase(
        self,
        name: str,
        *,
        run: ProfileRun | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> Iterator[None]:
        """Measure a phase in the supplied or currently active run."""
        if not self.enabled:
            yield
            return
        target = run or self._active_run.get()
        if target is None:
            yield
            return
        started_ns = perf_counter_ns()
        failed = False
        try:
            yield
        except BaseException:
            failed = True
            raise
        finally:
            target.add_phase(
                PhaseTiming(
                    name=name,
                    duration_ms=(perf_counter_ns() - started_ns) / 1_000_000,
                    metadata=dict(metadata or {}),
                    failed=failed,
                )
            )

    def report(self) -> ProfileReport:
        """Return a snapshot containing all completed and active runs."""
        return ProfileReport(tuple(self._runs))

    def clear(self) -> None:
        """Discard collected runs."""
        self._runs.clear()


__all__ = ["PhaseTiming", "PhaseSummary", "ProfileRun", "ProfileReport", "Profiler"]
