"""Deterministic redaction for secret-shaped event fields."""

from __future__ import annotations

from typing import Any


SECRET_PARTS = ("api_key", "apikey", "access_token", "refresh_token", "password", "secret", "credential", "authorization")


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: ("[REDACTED]" if any(part in key.lower() for part in SECRET_PARTS) else redact(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return [redact(item) for item in value]
    return value

