"""Deterministic redaction for secret-shaped event fields."""

from __future__ import annotations

from typing import Any


SECRET_PARTS = ("apikey", "accesstoken", "refreshtoken", "password", "secret",
                "credential", "authorization", "bearer", "privatekey", "signingkey")


def _secret_key(key: Any) -> bool:
    normalized = "".join(character for character in str(key).lower() if character.isalnum())
    return any(part in normalized for part in SECRET_PARTS)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: ("[REDACTED]" if _secret_key(key) else redact(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return [redact(item) for item in value]
    return value

