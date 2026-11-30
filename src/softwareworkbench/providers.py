"""Provider routing and deterministic failover."""

from __future__ import annotations

from typing import Any, Iterable

from .runtime import Decision


class AllProvidersFailed(RuntimeError):
    def __init__(self, errors: tuple[str, ...]) -> None:
        super().__init__("all implementation providers failed")
        self.errors = errors


class FailoverProvider:
    """Try providers in explicit order. The decision is never rewritten."""

    def __init__(self, providers: Iterable[Any]) -> None:
        self.providers = tuple(providers)
        if not self.providers:
            raise ValueError("at least one provider is required")

    def implement(self, decision: Decision) -> dict[str, Any]:
        errors: list[str] = []
        for provider in self.providers:
            try:
                return provider.implement(decision)
            except Exception as exc:
                errors.append(type(exc).__name__)
        raise AllProvidersFailed(tuple(errors))

