"""Small deterministic result-contract verification layer."""

from __future__ import annotations

import inspect
from typing import Any, Mapping

from .runtime import canonical, Decision


class ResultVerifier:
    """Validate provider output against a declared JSON-like object contract.

    The contract maps required field names to Python scalar/container types.
    Extra fields are rejected by default so model drift cannot silently change state.
    """

    def __init__(self, schema: Mapping[str, type], *, allow_extra: bool = False) -> None:
        self.schema = dict(schema)
        self.allow_extra = allow_extra

    def verify(self, result: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(result, dict):
            raise TypeError("result must be an object")
        missing = set(self.schema) - set(result)
        if missing:
            raise ValueError(f"result is missing fields: {sorted(missing)}")
        if not self.allow_extra:
            extra = set(result) - set(self.schema)
            if extra:
                raise ValueError(f"result has unexpected fields: {sorted(extra)}")
        for key, expected in self.schema.items():
            value = result[key]
            if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
                raise TypeError(f"result field {key!r} must be {expected.__name__}")
        canonical(result)
        return result


class VerifiedProvider:
    def __init__(self, provider: Any, verifier: ResultVerifier) -> None:
        self.provider = provider
        self.verifier = verifier
        self.provider_name = getattr(provider, "provider_name", type(provider).__name__)

    def implement(self, decision: Decision) -> dict[str, Any]:
        result = self.provider.implement(decision)
        self.last_usage = getattr(self.provider, "last_usage", None)
        return self.verifier.verify(result)


class AsyncVerifiedProvider:
    """Await provider output before applying the result contract."""

    def __init__(self, provider: Any, verifier: ResultVerifier) -> None:
        self.provider = provider
        self.verifier = verifier
        self.provider_name = getattr(provider, "provider_name", type(provider).__name__)

    async def implement(self, decision: Decision) -> dict[str, Any]:
        implementation = self.provider.implement
        if inspect.iscoroutinefunction(implementation) or inspect.iscoroutinefunction(
                getattr(implementation, "__call__", None)):
            result = implementation(decision)
        else:
            import asyncio
            result = await asyncio.to_thread(implementation, decision)
        if inspect.isawaitable(result):
            result = await result
        self.last_usage = getattr(self.provider, "last_usage", None)
        return self.verifier.verify(result)

