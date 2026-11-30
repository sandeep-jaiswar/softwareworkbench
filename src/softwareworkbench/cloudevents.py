"""CloudEvents mapping for committed SoftwareWorkbench events."""

from __future__ import annotations

from typing import Any

from .runtime import Event


def to_cloudevent(event: Event, *, source: str = "softwareworkbench") -> dict[str, Any]:
    if not event.event_id:
        raise ValueError("event must be sealed before CloudEvents conversion")
    return {"specversion": "1.0", "id": event.event_id, "source": source,
            "type": event.kind, "subject": str(event.sequence), "data": event.payload}


def from_cloudevent(document: dict[str, Any]) -> Event:
    required = {"specversion", "id", "source", "type", "subject", "data"}
    if not required.issubset(document) or document["specversion"] != "1.0":
        raise ValueError("invalid CloudEvent")
    try:
        sequence = int(document["subject"])
        payload = document["data"]
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid CloudEvent subject or data") from exc
    if not isinstance(payload, dict):
        raise ValueError("CloudEvent data must be an object")
    return Event(document["type"], payload, sequence, document["id"])

