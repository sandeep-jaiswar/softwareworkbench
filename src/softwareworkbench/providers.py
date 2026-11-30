"""Provider routing and deterministic failover."""

from __future__ import annotations

from typing import Any, Iterable
import inspect
import asyncio

from .runtime import Decision
from .controls import TokenBudget, estimate_tokens
import json


class AllProvidersFailed(RuntimeError):
    def __init__(self, errors: tuple[str, ...]) -> None:
        super().__init__("all implementation providers failed")
        self.errors = errors


class TokenBudgetExceeded(RuntimeError):
    pass


class BudgetedProvider:
    """Enforce a deterministic approximate token budget around any provider."""

    def __init__(self, provider: Any, budget: TokenBudget) -> None:
        self.provider = provider
        self.budget = budget

    def implement(self, decision: Decision) -> dict[str, Any]:
        request_tokens = estimate_tokens(json.dumps({"action": decision.action,
                                                      "arguments": decision.arguments}, sort_keys=True))
        if request_tokens > self.budget.input_tokens:
            raise TokenBudgetExceeded("input token budget exceeded")
        result = self.provider.implement(decision)
        self.last_usage = getattr(self.provider, "last_usage", None)
        output_tokens = estimate_tokens(json.dumps(result, sort_keys=True))
        if output_tokens > self.budget.output_tokens:
            raise TokenBudgetExceeded("output token budget exceeded")
        return result


class AsyncBudgetedProvider:
    """Enforce the same approximate token budget around async providers."""

    def __init__(self, provider: Any, budget: TokenBudget) -> None:
        self.provider = provider
        self.budget = budget

    async def implement(self, decision: Decision) -> dict[str, Any]:
        request_tokens = estimate_tokens(json.dumps({"action": decision.action,
                                                      "arguments": decision.arguments}, sort_keys=True))
        if request_tokens > self.budget.input_tokens:
            raise TokenBudgetExceeded("input token budget exceeded")
        implementation = self.provider.implement
        if inspect.iscoroutinefunction(implementation) or inspect.iscoroutinefunction(
                getattr(implementation, "__call__", None)):
            result = implementation(decision)
        else:
            result = await asyncio.to_thread(implementation, decision)
        if inspect.isawaitable(result):
            result = await result
        self.last_usage = getattr(self.provider, "last_usage", None)
        output_tokens = estimate_tokens(json.dumps(result, sort_keys=True))
        if output_tokens > self.budget.output_tokens:
            raise TokenBudgetExceeded("output token budget exceeded")
        return result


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
                result = provider.implement(decision)
                self.last_usage = getattr(provider, "last_usage", None)
                return result
            except Exception as exc:
                errors.append(type(exc).__name__)
        raise AllProvidersFailed(tuple(errors))


class AsyncFailoverProvider:
    """Try async providers in explicit order without rewriting the decision."""

    def __init__(self, providers: Iterable[Any]) -> None:
        self.providers = tuple(providers)
        if not self.providers:
            raise ValueError("at least one provider is required")

    async def implement(self, decision: Decision) -> dict[str, Any]:
        errors: list[str] = []
        for provider in self.providers:
            try:
                implementation = provider.implement
                if inspect.iscoroutinefunction(implementation) or inspect.iscoroutinefunction(
                        getattr(implementation, "__call__", None)):
                    result = implementation(decision)
                else:
                    result = await asyncio.to_thread(implementation, decision)
                if inspect.isawaitable(result):
                    result = await result
                self.last_usage = getattr(provider, "last_usage", None)
                return result
            except Exception as exc:
                errors.append(type(exc).__name__)
        raise AllProvidersFailed(tuple(errors))

