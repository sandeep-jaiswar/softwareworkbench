"""CloudEvents mapping for committed SoftwareWorkbench events."""

from __future__ import annotations

from typing import Any
import inspect
from copy import deepcopy

from .runtime import Event


def to_cloudevent(event: Event, *, source: str = "softwareworkbench") -> dict[str, Any]:
    if not event.event_id:
        raise ValueError("event must be sealed before CloudEvents conversion")
    return {"specversion": "1.0", "id": event.event_id, "source": source,
            "type": event.kind, "subject": str(event.sequence), "data": deepcopy(event.payload)}


def from_cloudevent(document: dict[str, Any]) -> Event:
    required = {"specversion", "id", "source", "type", "subject", "data"}
    if not isinstance(document, dict) or not required.issubset(document) or document["specversion"] != "1.0":
        raise ValueError("invalid CloudEvent")
    if any(not isinstance(document[field], str) or not document[field].strip()
           for field in ("id", "source", "type", "subject")):
        raise ValueError("invalid CloudEvent identity attributes")
    try:
        sequence = int(document["subject"])
        payload = document["data"]
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid CloudEvent subject or data") from exc
    if sequence < 1 or str(sequence) != document["subject"]:
        raise ValueError("invalid CloudEvent sequence")
    if not isinstance(payload, dict):
        raise ValueError("CloudEvent data must be an object")
    event = Event(document["type"], payload, sequence, document["id"])
    sealed = event.seal(sequence)
    if event.event_id != sealed.event_id:
        raise ValueError("CloudEvent event ID does not match committed event content")
    return sealed


class CloudEventPublisher:
    """Publish committed events to a sync or async CloudEvents sink."""

    def __init__(self, sink: Any, *, source: str = "softwareworkbench") -> None:
        self.sink = sink
        self.source = source

    def publish(self, event: Event) -> Any:
        return self.sink(to_cloudevent(event, source=self.source))

    async def publish_async(self, event: Event) -> Any:
        import asyncio

        document = to_cloudevent(event, source=self.source)
        if inspect.iscoroutinefunction(self.sink) or inspect.iscoroutinefunction(
                getattr(self.sink, "__call__", None)):
            result = self.sink(document)
        else:
            result = await asyncio.to_thread(self.sink, document)
        if inspect.isawaitable(result):
            return await result
        return result

