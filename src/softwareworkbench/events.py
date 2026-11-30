"""Event delivery, idempotent consumers, and deterministic replay."""

from __future__ import annotations

from typing import Callable, Iterable
from pathlib import Path
import json
import threading
import inspect

from .runtime import Event, EventLog, ExecutionState


class InMemoryEventBus:
    """At-least-once bus used for tests and local development."""

    def __init__(self) -> None:
        self._handlers: list[Callable[[Event], None]] = []
        self._lock = threading.Lock()

    def subscribe(self, handler: Callable[[Event], None]) -> None:
        with self._lock:
            self._handlers.append(handler)

    def _snapshot(self) -> tuple[Callable[[Event], None], ...]:
        with self._lock:
            return tuple(self._handlers)

    def publish(self, event: Event) -> None:
        for handler in self._snapshot():
            handler(event)


class AsyncInMemoryEventBus(InMemoryEventBus):
    def publish(self, event: Event) -> None:
        """Deliver sync events to async consumers without silently dropping them."""
        import asyncio

        for handler in self._snapshot():
            result = handler(event)
            if not inspect.isawaitable(result):
                continue
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                async def await_result() -> None:
                    await result
                asyncio.run(await_result())
            else:
                asyncio.ensure_future(result, loop=loop)

    async def publish_async(self, event: Event) -> None:
        for handler in self._snapshot():
            result = handler(event)
            if inspect.isawaitable(result):
                await result


class EventReplayDispatcher:
    """Republish verified committed events without executing providers."""

    def __init__(self, bus: InMemoryEventBus) -> None:
        self.bus = bus

    def dispatch(self, events: Iterable[Event]) -> int:
        verified = ExecutionReplayer.verify(events)
        for event in verified:
            self.bus.publish(event)
        return len(verified)


class AsyncEventReplayDispatcher:
    """Republish verified committed events to awaitable consumers."""

    def __init__(self, bus: AsyncInMemoryEventBus) -> None:
        self.bus = bus

    async def dispatch(self, events: Iterable[Event]) -> int:
        verified = ExecutionReplayer.verify(events)
        for event in verified:
            publish = getattr(self.bus, "publish_async", None) or self.bus.publish
            result = publish(event)
            if inspect.isawaitable(result):
                await result
        return len(verified)


class ReceiptStore:
    def __init__(self) -> None:
        self._receipts: set[tuple[str, str]] = set()
        self._pending: set[tuple[str, str]] = set()
        self._lock = threading.Lock()

    def claim(self, consumer: str, event_id: str) -> bool:
        key = (consumer, event_id)
        with self._lock:
            if key in self._receipts or key in self._pending:
                return False
            self._pending.add(key)
            return True

    def commit(self, consumer: str, event_id: str) -> None:
        with self._lock:
            key = (consumer, event_id)
            self._pending.discard(key)
            self._receipts.add(key)

    def release(self, consumer: str, event_id: str) -> None:
        with self._lock:
            self._pending.discard((consumer, event_id))


class JsonlReceiptStore(ReceiptStore):
    _path_locks: dict[str, threading.Lock] = {}
    _path_locks_guard = threading.Lock()

    def __init__(self, path: str | Path) -> None:
        super().__init__()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        path_key = str(self.path.resolve())
        with self._path_locks_guard:
            self._lock = self._path_locks.setdefault(path_key, threading.Lock())
        with self._lock:
            self._reload_unlocked()

    def _reload_unlocked(self) -> None:
        current_size = self.path.stat().st_size if self.path.exists() else 0
        if current_size == getattr(self, "_known_size", -1):
            return
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                if (not isinstance(record, list) or len(record) != 2
                        or not all(isinstance(item, str) for item in record)):
                    raise ValueError("invalid receipt record")
                self._receipts.add((record[0], record[1]))
        self._known_size = current_size

    def claim(self, consumer: str, event_id: str) -> bool:
        with self._lock:
            self._reload_unlocked()
            key = (consumer, event_id)
            if key in self._receipts or key in self._pending:
                return False
            self._pending.add(key)
            return True

    def commit(self, consumer: str, event_id: str) -> None:
        key = (consumer, event_id)
        with self._lock:
            self._reload_unlocked()
            if key in self._receipts:
                self._pending.discard(key)
                return
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps([consumer, event_id], separators=(",", ":")) + "\n")
                stream.flush()
                import os
                os.fsync(stream.fileno())
            self._pending.discard(key)
            self._receipts.add(key)
            self._known_size = self.path.stat().st_size


class IdempotentConsumer:
    def __init__(self, name: str, handler: Callable[[Event], None], *, receipts: ReceiptStore | None = None) -> None:
        self.name = name
        self.handler = handler
        self.receipts = receipts or ReceiptStore()

    def __call__(self, event: Event) -> None:
        if self.receipts.claim(self.name, event.event_id):
            try:
                self.handler(event)
            except Exception:
                self.receipts.release(self.name, event.event_id)
                raise
            self.receipts.commit(self.name, event.event_id)


class ExecutionReplayer:
    """Rebuild execution state from committed events without calling a provider."""

    @staticmethod
    def verify(events: Iterable[Event]) -> tuple[Event, ...]:
        source = tuple(events)
        for expected_sequence, event in enumerate(source, 1):
            if event.sequence != expected_sequence or event.event_id != event.seal(expected_sequence).event_id:
                raise ValueError(f"event integrity check failed at sequence {expected_sequence}")
        return source

    def replay(self, events: Iterable[Event], *, run_id: str | None = None) -> ExecutionState:
        source = self.verify(events)
        if run_id is None:
            starts = [event for event in source if event.kind == "run.started"]
            if not starts:
                raise ValueError("event stream does not contain run.started")
            run_id = starts[-1].payload["run_id"]
        source = tuple(event for event in source if event.payload.get("run_id") == run_id)
        state: ExecutionState | None = None
        for event in source:
            if event.kind == "run.started":
                manifest = event.payload.get("manifest", {})
                budget = manifest.get("budget", {})
                from .controls import TokenBudget
                state = ExecutionState(
                    event.payload["goal"], token_budget=TokenBudget(
                        int(budget.get("input_tokens", 4096)),
                        int(budget.get("output_tokens", 1024))),
                    tools=tuple(manifest.get("tools", ())),
                    policy_version=str(manifest.get("policy_version", "rego-v1")),
                    max_attempts=int(manifest.get("max_attempts", 3)))
            elif state is None:
                raise ValueError("event stream does not start with run.started")
            elif event.kind == "effect.succeeded":
                result = event.payload["result"]
                state.facts.update(result)
                state.attempts = 0
                if event.payload["action"] == "implement":
                    state.completed = True
            elif event.kind == "effect.failed":
                state.attempts += 1
            elif event.kind == "run.completed":
                state.completed = event.payload["completed"]
                state.attempts = event.payload["attempts"]
        if state is None:
            raise ValueError("event stream is empty")
        return state

