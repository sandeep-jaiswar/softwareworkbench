"""Durable append-only event log using newline-delimited JSON."""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading

from .runtime import Event, EventLog, canonical


class JsonlEventLog(EventLog):
    """A small local event store suitable for development and replay fixtures.

    The file is opened in append mode and every append is flushed before it is
    returned. By default, every append is also synced; with ``sync_every=N``,
    the file is synced after each N appends on this instance. Production brokers
    can implement the same EventLog contract.
    """

    _path_locks: dict[str, threading.Lock] = {}
    _path_locks_guard = threading.Lock()

    def __init__(self, path: str | Path, *, sync_every: int = 1) -> None:
        if sync_every < 1:
            raise ValueError("sync_every must be positive")
        self.path = Path(path)
        self.sync_every = sync_every
        self._appends_since_sync = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._events: list[Event] = []
        path_key = str(self.path.resolve())
        with self._path_locks_guard:
            self._lock = self._path_locks.setdefault(path_key, threading.Lock())
        if self.path.exists():
            self._events = self._read()
        self._known_size = self.path.stat().st_size if self.path.exists() else 0

    def append(self, event: Event) -> Event:
        with self._lock:
            current_size = self.path.stat().st_size if self.path.exists() else 0
            if current_size != self._known_size:
                self._events = self._read()
            sealed = event.seal(len(self._events) + 1)
            record = {"kind": sealed.kind, "payload": sealed.payload,
                      "sequence": sealed.sequence, "event_id": sealed.event_id}
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(canonical(record) + "\n")
                stream.flush()
                self._appends_since_sync += 1
                if self._appends_since_sync >= self.sync_every:
                    os.fsync(stream.fileno())
                    self._appends_since_sync = 0
            self._events.append(sealed)
            self._known_size = self.path.stat().st_size
            return sealed

    def _read(self) -> list[Event]:
        events: list[Event] = []
        for line_number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                record = json.loads(line)
                event = Event(record["kind"], record["payload"], record["sequence"], record["event_id"])
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                raise ValueError(f"invalid event at line {line_number}") from exc
            expected = event.seal(event.sequence)
            if event.sequence != len(events) + 1 or event.event_id != expected.event_id:
                raise ValueError(f"event integrity check failed at line {line_number}")
            events.append(event)
        return events

