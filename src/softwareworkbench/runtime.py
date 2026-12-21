"""Provider-neutral, replayable agent runtime.

The core intentionally uses only the Python standard library. A production adapter
may wrap LangChain/LangGraph, but it must preserve these boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from copy import deepcopy
from contextlib import contextmanager, nullcontext
from typing import Any, Callable, Protocol
import threading
import time
from .controls import RunManifest, TokenBudget
from .redaction import redact
from .healing import FailureInfo, classify_failure


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class Event:
    kind: str
    payload: dict[str, Any]
    sequence: int = 0
    event_id: str = ""

    def seal(self, sequence: int) -> "Event":
        payload = json.loads(canonical(redact(deepcopy(self.payload))))
        body = {"kind": self.kind, "payload": payload, "sequence": sequence}
        digest = sha256(canonical(body).encode()).hexdigest()
        return Event(self.kind, payload, sequence, digest)


class EventLog:
    """Thread-safe append-only in-memory log.

    Durable implementations, such as ``JsonlEventLog``, use this contract.
    """

    def __init__(self) -> None:
        self._events: list[Event] = []
        self._lock = threading.Lock()

    def append(self, event: Event) -> Event:
        with self._lock:
            sealed = event.seal(len(self._events) + 1)
            self._events.append(sealed)
            return sealed

    def all(self) -> tuple[Event, ...]:
        with self._lock:
            return tuple(self._events)


@dataclass
class ExecutionState:
    goal: str
    facts: dict[str, Any] = field(default_factory=dict)
    attempts: int = 0
    completed: bool = False
    token_budget: TokenBudget = field(default_factory=lambda: TokenBudget(4096, 1024))
    tools: tuple[str, ...] = ()
    policy_version: str = "rego-v1"
    max_attempts: int | None = None


def state_input(state: ExecutionState) -> dict[str, Any]:
    """Return the explicit, JSON-compatible decision input shared by adapters."""
    return {"goal": state.goal, "facts": deepcopy(state.facts), "attempts": state.attempts,
            "completed": state.completed,
            "policy_version": state.policy_version,
            "max_attempts": state.max_attempts if state.max_attempts is not None else 3,
            "token_budget": {"input": state.token_budget.input_tokens,
                             "output": state.token_budget.output_tokens},
            "tools": sorted(set(state.tools))}


@dataclass(frozen=True)
class Decision:
    action: str
    arguments: dict[str, Any]
    rationale: str
    policy_version: str = "rego-v1"


ALLOWED_ACTIONS = frozenset({"inspect", "implement", "repair", "tool", "finish"})


def validate_decision(decision: Decision, *, expected_policy_version: str | None = None) -> Decision:
    """Reject malformed or model-produced decisions before they enter state."""
    if decision.action not in ALLOWED_ACTIONS:
        raise ValueError(f"unsupported action: {decision.action}")
    if not isinstance(decision.arguments, dict):
        raise TypeError("decision arguments must be an object")
    if not decision.rationale.strip():
        raise ValueError("decision rationale must not be empty")
    if not decision.policy_version.strip():
        raise ValueError("decision policy version must not be empty")
    if expected_policy_version is not None and decision.policy_version != expected_policy_version:
        raise ValueError("decision policy version does not match runtime policy")
    if decision.action == "tool":
        name = decision.arguments.get("name")
        arguments = decision.arguments.get("arguments", {})
        if not isinstance(name, str) or not name.strip():
            raise ValueError("tool decision requires a non-empty name")
        if not isinstance(arguments, dict):
            raise TypeError("tool decision arguments must be an object")
    if decision.action == "repair" and "action" in decision.arguments:
        if not isinstance(decision.arguments["action"], str) or not decision.arguments["action"].strip():
            raise ValueError("repair action must be a non-empty string")
    canonical(decision.arguments)
    return decision


def provider_name(provider: Any) -> str:
    """Return a stable provider identity through transparent wrappers."""
    return str(getattr(provider, "provider_name", type(provider).__name__))


class ImplementationProvider(Protocol):
    def implement(self, decision: Decision) -> dict[str, Any]: ...


class DecisionEngine(Protocol):
    def decide(self, state: ExecutionState) -> Decision: ...


class AgentRuntime:
    def __init__(self, provider: ImplementationProvider, *, log: EventLog | None = None,
                 decide: Callable[[ExecutionState], Decision] | None = None,
                 engine: DecisionEngine | None = None, healer: Any | None = None,
                 bus: Any | None = None, model_name: str | None = None,
                 token_budget: TokenBudget | None = None, policy_version: str = "rego-v1",
                 tools: tuple[str, ...] = (), enforce_policy_version: bool = False,
                 fallback_providers: tuple[ImplementationProvider, ...] = (),
                 tool_executor: Callable[[str, dict[str, Any]], Any] | None = None,
                 profiler: Any | None = None) -> None:
        self.provider = provider
        self._providers = (provider, *fallback_providers)
        self._provider_index = 0
        self.log = log or EventLog()
        if healer is None:
            from .healing import SelfHealer
            healer = SelfHealer()
        self.healer = healer
        if decide is not None and engine is not None:
            raise ValueError("provide decide or engine, not both")
        if engine is None:
            from .rego import RegoFixtureEngine
            engine = RegoFixtureEngine(policy_version if enforce_policy_version else None,
                                       max_attempts=self.healer.max_attempts)
        self._decide = decide or engine.decide
        self.bus = bus
        self.model_name = model_name or type(provider).__name__
        self.token_budget = token_budget or TokenBudget(4096, 1024)
        self.policy_version = policy_version
        self.tools = tuple(sorted(set(tools)))
        self.enforce_policy_version = enforce_policy_version
        self.tool_executor = tool_executor
        self.profiler = profiler
        self._profiling_enabled = profiler is not None and getattr(profiler, "enabled", True)
        self._profile_results: dict[str, float] = {}
        self._profile_run_context: Any | None = None
        self._run_id: str | None = None

    @property
    def profile_results(self) -> dict[str, float]:
        return dict(self._profile_results)

    def _record_profile(self, phase: str, elapsed_ns: int) -> None:
        if not self._profiling_enabled:
            return
        duration_ms = elapsed_ns / 1_000_000
        self._profile_results[phase] = self._profile_results.get(phase, 0.0) + duration_ms
        recorder = getattr(self.profiler, "record_phase", None) or getattr(self.profiler, "record", None)
        if callable(recorder):
            try:
                recorder(phase, duration_ms, run_id=self._run_id)
            except TypeError:
                recorder(phase, duration_ms)

    def _start_profile(self, run_id: str) -> int | None:
        if not self._profiling_enabled:
            return None
        self._profile_results = {}
        run_context = getattr(self.profiler, "run", None)
        if callable(run_context):
            self._profile_run_context = run_context(run_id)
            self._profile_run_context.__enter__()
        return time.perf_counter_ns()

    def _finish_profile(self, started_ns: int | None) -> None:
        if started_ns is None:
            return
        self._record_profile("total_run", time.perf_counter_ns() - started_ns)
        if self._profile_run_context is not None:
            self._profile_run_context.__exit__(None, None, None)
            self._profile_run_context = None
        else:
            finish = getattr(self.profiler, "end_run", None) or getattr(self.profiler, "report", None)
            if callable(finish):
                try:
                    finish(self._run_id, self.profile_results)
                except TypeError:
                    finish(self.profile_results)

    @contextmanager
    def _profile_phase(self, phase: str):
        if not self._profiling_enabled:
            yield
            return
        phase_context = getattr(self.profiler, "phase", None)
        started = time.perf_counter_ns()
        try:
            with phase_context(phase) if callable(phase_context) else nullcontext():
                yield
        finally:
            self._record_profile(phase, time.perf_counter_ns() - started)

    def _execute_tool(self, decision: Decision) -> dict[str, Any]:
        if self.tool_executor is None:
            raise RuntimeError("tool decision requires a configured tool executor")
        name = decision.arguments.get("name")
        arguments = decision.arguments.get("arguments", {})
        if not isinstance(name, str) or not name:
            raise ValueError("tool decision requires a non-empty name")
        if not isinstance(arguments, dict):
            raise TypeError("tool decision arguments must be an object")
        result = self.tool_executor(name, arguments)
        if hasattr(result, "ok") and not result.ok:
            from .tools import ToolExecutionError
            if getattr(result, "retryable", True) is False:
                raise PermissionError("tool authorization denied")
            raise ToolExecutionError(FailureInfo(
                getattr(result, "error_code", None) or "tool_failure", True,
                getattr(result, "suggested_repair", None) or "retry"))
        return {"tool": name, "output": getattr(result, "output", result)}

    def _switch_provider(self) -> bool:
        if self._provider_index + 1 >= len(self._providers):
            return False
        self._provider_index += 1
        self.provider = self._providers[self._provider_index]
        return True

    def _resolve_repair(self, repair: Any) -> Any:
        if repair.name == "switch_provider" and self._provider_index + 1 >= len(self._providers):
            from .healing import RepairAction
            return RepairAction("retry", repair.attempt, "no-fallback-provider")
        return repair

    def _emit(self, event: Event) -> Event:
        if self._run_id is not None and "run_id" not in event.payload:
            event = Event(event.kind, {**event.payload, "run_id": self._run_id})
        with self._profile_phase("event_append"):
            committed = self.log.append(event)
        if self.bus is not None:
            self.bus.publish(committed)
        return committed

    @staticmethod
    def _failure_payload(exc: BaseException) -> dict[str, Any]:
        failure = classify_failure(exc)
        return {"error": type(exc).__name__, "error_code": failure.code,
                "retryable": failure.retryable, "suggested_repair": failure.repair}

    def _plan_failure(self, exc: BaseException, attempt: int):
        failure = classify_failure(exc)
        if not failure.retryable:
            from .healing import RepairAction
            return RepairAction("stop", attempt, failure.code)
        return self.healer.plan(type(exc).__name__, attempt)

    def run(self, goal: str, *, initial_facts: dict[str, Any] | None = None,
            run_id: str | None = None) -> ExecutionState:
        budget = self.token_budget or TokenBudget(4096, 1024)
        manifest = RunManifest.create(
            goal, policy_version=self.policy_version, model=self.model_name,
            budget=budget, tools=self.tools, inputs=dict(initial_facts or {}),
            max_attempts=self.healer.max_attempts,
        )
        effective_run_id = run_id or manifest.run_id
        started = self._start_profile(effective_run_id)
        try:
            return self._run(goal, initial_facts=initial_facts, run_id=effective_run_id)
        finally:
            self._finish_profile(started)

    def _run(self, goal: str, *, initial_facts: dict[str, Any] | None = None,
             run_id: str | None = None) -> ExecutionState:
        state = ExecutionState(goal, dict(initial_facts or {}), token_budget=self.token_budget,
                               tools=self.tools, policy_version=self.policy_version,
                               max_attempts=self.healer.max_attempts)
        manifest = RunManifest.create(goal, policy_version=self.policy_version, model=self.model_name,
                                      budget=self.token_budget, tools=self.tools, inputs=state.facts,
                                      max_attempts=self.healer.max_attempts)
        if run_id is not None:
            manifest = type(manifest)(run_id, manifest.run_fingerprint, manifest.goal,
                                      manifest.policy_version, manifest.model, manifest.budget,
                                      manifest.max_attempts, manifest.tools, manifest.input_hash)
        self._run_id = manifest.run_id
        self._emit(Event("run.started", {"goal": goal, "run_id": manifest.run_id,
                                          "manifest": manifest.__dict__ | {"budget": manifest.budget.__dict__}}))
        while not state.completed and state.attempts < self.healer.max_attempts:
            try:
                with self._profile_phase("decision"):
                    raw_decision = self._decide(state)
            except Exception as exc:
                state.attempts += 1
                self._emit(Event("decision.failed", self._failure_payload(exc)))
                repair = self._resolve_repair(
                    self.healer.validate(self._plan_failure(exc, state.attempts)))
                self._emit(Event("run.repair_requested", {
                    "attempt": state.attempts, "reason": type(exc).__name__, "action": repair.name,
                }))
                self.healer.apply(repair, state.facts)
                if repair.name == "switch_provider":
                    self._switch_provider()
                if repair.name == "stop":
                    break
                continue
            try:
                decision = validate_decision(raw_decision, expected_policy_version=(self.policy_version if self.enforce_policy_version else None))
            except Exception as exc:
                self._emit(Event("decision.rejected", self._failure_payload(exc)))
                self._emit(Event("run.completed", {"completed": False, "attempts": state.attempts,
                                                     "reason": "decision-rejected"}))
                raise
            self._emit(Event("decision.made", {
                "decision": decision.__dict__,
                "state": state_input(state),
            }))
            if decision.action == "finish":
                state.completed = True
                break
            if decision.action == "repair":
                state.attempts += 1
                from .healing import RepairAction
                requested = decision.arguments.get("action", "retry")
                try:
                    repair = self.healer.validate(RepairAction(requested, state.attempts,
                                                               decision.arguments.get("reason", "policy")))
                except (TypeError, ValueError):
                    repair = RepairAction("stop", state.attempts, "unknown-repair-action")
                repair = self._resolve_repair(repair)
                self._emit(Event("run.repair_requested", {
                    **decision.arguments, "attempt": state.attempts, "action": repair.name,
                }))
                self.healer.apply(repair, state.facts)
                if repair.name == "switch_provider":
                    self._switch_provider()
                if repair.name == "stop":
                    break
                continue
            try:
                phase = "tool_effect" if decision.action == "tool" else "provider_effect"
                with self._profile_phase(phase):
                    result = (self._execute_tool(decision) if decision.action == "tool"
                              else self.provider.implement(decision))
                if not isinstance(result, dict):
                    raise TypeError("provider result must be an object")
                canonical(result)
                usage = getattr(self.provider, "last_usage", None)
                effect = {"action": decision.action,
                          "provider": ("tool-registry" if decision.action == "tool"
                                       else provider_name(self.provider)), "result": result}
                if usage is not None and hasattr(usage, "as_dict"):
                    effect["usage"] = usage.as_dict()
                self._emit(Event("effect.succeeded", effect))
                state.facts.update(result)
                state.attempts = 0
                if decision.action == "implement":
                    state.completed = True
            except Exception as exc:  # boundary: failure becomes data, then bounded repair
                state.attempts += 1
                self._emit(Event("effect.failed", {"action": decision.action,
                                                     "provider": provider_name(self.provider),
                                                     **self._failure_payload(exc)}))
                repair = self._resolve_repair(
                    self.healer.validate(self._plan_failure(exc, state.attempts)))
                self._emit(Event("run.repair_requested", {
                    "attempt": state.attempts,
                    "reason": type(exc).__name__,
                    "action": repair.name,
                }))
                self.healer.apply(repair, state.facts)
                if repair.name == "switch_provider":
                    self._switch_provider()
                if repair.name == "stop":
                    break
        self._emit(Event("run.completed", {"completed": state.completed, "attempts": state.attempts}))
        return state

