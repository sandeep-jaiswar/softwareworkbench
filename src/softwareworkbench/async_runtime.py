"""Async execution runtime using the same contracts and event envelopes."""

from __future__ import annotations

import inspect
import asyncio
import time
from contextlib import contextmanager, nullcontext
from typing import Any

from .controls import RunManifest, TokenBudget
from .healing import SelfHealer, classify_failure
from .runtime import (Decision, Event, EventLog, ExecutionState, canonical, provider_name,
                      state_input, validate_decision)


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


async def _invoke_nonblocking(callable_object: Any, *args: Any) -> Any:
    """Invoke async callables directly and sync callables off the event loop."""
    is_async = inspect.iscoroutinefunction(callable_object) or inspect.iscoroutinefunction(
        getattr(callable_object, "__call__", None)
    )
    if is_async:
        return await callable_object(*args)
    result = await asyncio.to_thread(callable_object, *args)
    return await _maybe_await(result)


class AsyncAgentRuntime:
    def __init__(self, provider: Any, *, engine: Any | None = None, decide: Any | None = None,
                 log: EventLog | None = None, bus: Any | None = None, policy_version: str = "rego-v1",
                 model_name: str | None = None, token_budget: TokenBudget | None = None,
                 healer: SelfHealer | None = None, enforce_policy_version: bool = False,
                 tools: tuple[str, ...] = (), fallback_providers: tuple[Any, ...] = (),
                 tool_executor: Any | None = None, profiler: Any | None = None) -> None:
        if engine is not None and decide is not None:
            raise ValueError("provide decide or engine, not both")
        self.healer = healer or SelfHealer()
        if engine is None:
            from .rego import RegoFixtureEngine
            engine = RegoFixtureEngine(policy_version if enforce_policy_version else None,
                                       max_attempts=self.healer.max_attempts)
        self.provider = provider
        self._providers = (provider, *fallback_providers)
        self._provider_index = 0
        self.engine = engine
        self._decide = decide or engine.decide
        self.log = log or EventLog()
        self.bus = bus
        self.policy_version = policy_version
        self.model_name = model_name or type(provider).__name__
        self.token_budget = token_budget or TokenBudget(4096, 1024)
        self.enforce_policy_version = enforce_policy_version
        self.tools = tuple(sorted(set(tools)))
        self.tool_executor = tool_executor
        self.profiler = profiler
        self._run_id: str | None = None

    @contextmanager
    def _profile_phase(self, phase: str):
        if self.profiler is None or getattr(self.profiler, "enabled", True) is False:
            yield
            return
        phase_context = getattr(self.profiler, "phase", None)
        started = time.perf_counter()
        try:
            with phase_context(phase) if callable(phase_context) else nullcontext():
                yield
        finally:
            recorder = getattr(self.profiler, "record_phase", None) or getattr(self.profiler, "record", None)
            if callable(recorder) and not callable(phase_context):
                try:
                    recorder(phase, (time.perf_counter() - started) * 1000)
                except Exception:
                    pass

    @contextmanager
    def _profile_run(self, run_id: str):
        run = getattr(self.profiler, "run", None) if self.profiler is not None else None
        if callable(run):
            with run(run_id):
                yield
        else:
            yield

    async def _execute_tool(self, decision: Decision) -> dict[str, Any]:
        if self.tool_executor is None:
            raise RuntimeError("tool decision requires a configured tool executor")
        name = decision.arguments.get("name")
        arguments = decision.arguments.get("arguments", {})
        if not isinstance(name, str) or not name:
            raise ValueError("tool decision requires a non-empty name")
        if not isinstance(arguments, dict):
            raise TypeError("tool decision arguments must be an object")
        result = await _invoke_nonblocking(self.tool_executor, name, arguments)
        if hasattr(result, "ok") and not result.ok:
            from .tools import ToolExecutionError
            if getattr(result, "retryable", True) is False:
                raise PermissionError("tool authorization denied")
            from .healing import FailureInfo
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

    async def _emit(self, event: Event) -> None:
        if self._run_id is not None and "run_id" not in event.payload:
            event = Event(event.kind, {**event.payload, "run_id": self._run_id})
        with self._profile_phase("event_append"):
            committed = await asyncio.to_thread(self.log.append, event)
        if self.bus is not None:
            publish = getattr(self.bus, "publish_async", None) or getattr(self.bus, "publish")
            await _maybe_await(publish(committed))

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

    async def run(self, goal: str, *, initial_facts: dict[str, Any] | None = None,
                  run_id: str | None = None) -> ExecutionState:
        budget = self.token_budget or TokenBudget(4096, 1024)
        manifest = RunManifest.create(
            goal, policy_version=self.policy_version, model=self.model_name,
            budget=budget, tools=self.tools, inputs=dict(initial_facts or {}),
            max_attempts=self.healer.max_attempts,
        )
        effective_run_id = run_id or manifest.run_id
        with self._profile_run(effective_run_id):
            with self._profile_phase("total_run"):
                return await self._run(goal, initial_facts=initial_facts,
                                       run_id=effective_run_id)

    async def _run(self, goal: str, *, initial_facts: dict[str, Any] | None = None,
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
        await self._emit(Event("run.started", {"goal": goal, "run_id": manifest.run_id,
                                                "manifest": manifest.__dict__ | {"budget": manifest.budget.__dict__}}))
        while not state.completed and state.attempts < self.healer.max_attempts:
            try:
                with self._profile_phase("decision"):
                    raw_decision = await _invoke_nonblocking(self._decide, state)
            except Exception as exc:
                state.attempts += 1
                await self._emit(Event("decision.failed", self._failure_payload(exc)))
                repair = self._resolve_repair(
                    self.healer.validate(self._plan_failure(exc, state.attempts)))
                await self._emit(Event("run.repair_requested", {
                    "attempt": state.attempts, "reason": type(exc).__name__, "action": repair.name,
                }))
                self.healer.apply(repair, state.facts)
                if repair.name == "switch_provider":
                    self._switch_provider()
                if repair.name == "stop":
                    break
                continue
            try:
                decision = validate_decision(raw_decision,
                                             expected_policy_version=(self.policy_version if self.enforce_policy_version else None))
            except Exception as exc:
                await self._emit(Event("decision.rejected", self._failure_payload(exc)))
                await self._emit(Event("run.completed", {"completed": False, "attempts": state.attempts,
                                                          "reason": "decision-rejected"}))
                raise
            await self._emit(Event("decision.made", {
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
                await self._emit(Event("run.repair_requested", {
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
                    result = (await self._execute_tool(decision) if decision.action == "tool"
                              else await _invoke_nonblocking(self.provider.implement, decision))
                if not isinstance(result, dict):
                    raise TypeError("provider result must be an object")
                canonical(result)
                effect = {"action": decision.action,
                          "provider": ("tool-registry" if decision.action == "tool"
                                       else provider_name(self.provider)), "result": result}
                usage = getattr(self.provider, "last_usage", None)
                if usage is not None and hasattr(usage, "as_dict"):
                    effect["usage"] = usage.as_dict()
                await self._emit(Event("effect.succeeded", effect))
                state.facts.update(result)
                state.attempts = 0
                if decision.action == "implement":
                    state.completed = True
            except Exception as exc:
                state.attempts += 1
                await self._emit(Event("effect.failed", {"action": decision.action,
                                                          "provider": provider_name(self.provider),
                                                          **self._failure_payload(exc)}))
                repair = self._resolve_repair(
                    self.healer.validate(self._plan_failure(exc, state.attempts)))
                await self._emit(Event("run.repair_requested", {"attempt": state.attempts,
                                                                  "reason": type(exc).__name__, "action": repair.name}))
                self.healer.apply(repair, state.facts)
                if repair.name == "switch_provider":
                    self._switch_provider()
                if repair.name == "stop":
                    break
        await self._emit(Event("run.completed", {"completed": state.completed, "attempts": state.attempts}))
        return state

