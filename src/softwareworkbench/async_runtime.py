"""Async execution runtime using the same contracts and event envelopes."""

from __future__ import annotations

import inspect
import asyncio
import time
from contextlib import contextmanager
from typing import Any

from .controls import RunManifest, TokenBudget
from .healing import SelfHealer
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

    def _record_profile(self, phase: str, started: float) -> None:
        """Record a phase without making profiling part of the runtime contract.

        The profiler is deliberately duck-typed so this runtime remains usable when
        the optional profiling module is not installed.  ``record_phase`` is the
        preferred API; ``record`` is accepted for small/custom profilers.  A
        profiler must never be able to change workflow behavior, so disabled or
        unsupported profilers are simply ignored.
        """
        profiler = self.profiler
        if profiler is None or getattr(profiler, "enabled", True) is False:
            return
        duration_ms = (time.perf_counter() - started) * 1000
        recorder = getattr(profiler, "record_phase", None)
        if not callable(recorder):
            recorder = getattr(profiler, "record", None)
        if callable(recorder):
            try:
                recorder(phase, duration_ms)
            except Exception:
                return

    @contextmanager
    def _profile_run(self, run_id: str | None):
        profiler = self.profiler
        run = getattr(profiler, "run", None) if profiler is not None else None
        if not callable(run):
            yield
            return
        with run(run_id):
            yield

    @contextmanager
    def _profile_phase_context(self, phase: str):
        profiler = self.profiler
        phase_context = getattr(profiler, "phase", None) if profiler is not None else None
        if not callable(phase_context):
            yield None
            return
        with phase_context(phase):
            yield None

    async def _profile_async(self, phase: str, operation: Any) -> Any:
        if callable(getattr(self.profiler, "phase", None)):
            with self._profile_phase_context(phase):
                return await operation()
        started = time.perf_counter()
        try:
            return await operation()
        finally:
            self._record_profile(phase, started)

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
            raise PermissionError(getattr(result, "error", None) or "tool execution failed")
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
        committed = await self._profile_async(
            "event_append", lambda: asyncio.to_thread(self.log.append, event)
        )
        if self.bus is not None:
            publish = getattr(self.bus, "publish_async", None) or getattr(self.bus, "publish")
            await _maybe_await(publish(committed))

    async def run(self, goal: str, *, initial_facts: dict[str, Any] | None = None) -> ExecutionState:
        # Compute the deterministic identity before opening the profiler context
        # so profiles can be joined to committed run events.
        budget = self.token_budget or TokenBudget(4096, 1024)
        manifest = RunManifest.create(
            goal, policy_version=self.policy_version, model=self.model_name,
            budget=budget, tools=self.tools, inputs=dict(initial_facts or {}),
            max_attempts=self.healer.max_attempts,
        )
        self._run_id = manifest.run_id
        started = time.perf_counter()
        try:
            with self._profile_run(self._run_id):
                with self._profile_phase_context("total_run"):
                    return await self._run(goal, initial_facts=initial_facts)
        finally:
            if not callable(getattr(self.profiler, "phase", None)):
                self._record_profile("total_run", started)

    async def _run(self, goal: str, *, initial_facts: dict[str, Any] | None = None) -> ExecutionState:
        state = ExecutionState(goal, dict(initial_facts or {}), token_budget=self.token_budget,
                               tools=self.tools, policy_version=self.policy_version,
                               max_attempts=self.healer.max_attempts)
        manifest = RunManifest.create(goal, policy_version=self.policy_version, model=self.model_name,
                                      budget=self.token_budget, tools=self.tools, inputs=state.facts,
                                      max_attempts=self.healer.max_attempts)
        self._run_id = manifest.run_id
        await self._emit(Event("run.started", {"goal": goal, "run_id": manifest.run_id,
                                                "manifest": manifest.__dict__ | {"budget": manifest.budget.__dict__}}))
        while not state.completed and state.attempts < self.healer.max_attempts:
            try:
                raw_decision = await self._profile_async(
                    "decision", lambda: _invoke_nonblocking(self._decide, state)
                )
            except Exception as exc:
                state.attempts += 1
                await self._emit(Event("decision.failed", {"error": type(exc).__name__}))
                repair = self._resolve_repair(
                    self.healer.validate(self.healer.plan(type(exc).__name__, state.attempts)))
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
                await self._emit(Event("decision.rejected", {"error": type(exc).__name__}))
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
                result = await self._profile_async(
                    phase,
                    lambda: (self._execute_tool(decision) if decision.action == "tool"
                             else _invoke_nonblocking(self.provider.implement, decision)),
                )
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
                                                          "error": type(exc).__name__}))
                repair = self._resolve_repair(
                    self.healer.validate(self.healer.plan(type(exc).__name__, state.attempts)))
                await self._emit(Event("run.repair_requested", {"attempt": state.attempts,
                                                                  "reason": type(exc).__name__, "action": repair.name}))
                self.healer.apply(repair, state.facts)
                if repair.name == "switch_provider":
                    self._switch_provider()
                if repair.name == "stop":
                    break
        await self._emit(Event("run.completed", {"completed": state.completed, "attempts": state.attempts}))
        return state

