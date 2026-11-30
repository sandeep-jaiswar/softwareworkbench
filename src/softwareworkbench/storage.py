"""Durable append-only event log using newline-delimited JSON."""

from __future__ import annotations

import json
from pathlib import Path
import threading

from .runtime import Event, EventLog, canonical


class JsonlEventLog(EventLog):
    """A small local event store suitable for development and replay fixtures.

    The file is opened in append mode. Every append is flushed and synced before
    it is returned. Production brokers can implement the same EventLog contract.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._events: list[Event] = []
        self._lock = threading.Lock()
        if self.path.exists():
            self._events = self._read()

    def append(self, event: Event) -> Event:
        with self._lock:
            sealed = event.seal(len(self._events) + 1)
            record = {"kind": sealed.kind, "payload": sealed.payload,
                      "sequence": sealed.sequence, "event_id": sealed.event_id}
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(canonical(record) + "\n")
                stream.flush()
                import os
                os.fsync(stream.fileno())
            self._events.append(sealed)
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

