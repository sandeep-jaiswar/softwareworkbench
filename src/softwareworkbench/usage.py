"""Deterministic provider usage accounting."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import inspect
import asyncio
from typing import Any

from .controls import estimate_tokens
from .runtime import Decision


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    estimated: bool = True

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def usage_from_response(response: Any) -> Usage | None:
    """Normalize common OpenAI-compatible and Anthropic usage fields."""
    raw = response.get("usage") if isinstance(response, dict) else None
    if not isinstance(raw, dict):
        return None
    input_tokens = raw.get("input_tokens", raw.get("prompt_tokens"))
    output_tokens = raw.get("output_tokens", raw.get("completion_tokens"))
    if not isinstance(input_tokens, int) or not isinstance(output_tokens, int):
        return None
    return Usage(input_tokens, output_tokens, estimated=False)


class UsageTrackingProvider:
    def __init__(self, provider: Any) -> None:
        self.provider = provider
        self.last_usage = Usage(0, 0)

    def implement(self, decision: Decision) -> dict[str, Any]:
        result = self.provider.implement(decision)
        self.last_usage = Usage(
            estimate_tokens(json.dumps({"action": decision.action, "arguments": decision.arguments}, sort_keys=True)),
            estimate_tokens(json.dumps(result, sort_keys=True)),
        )
        return result


class AsyncUsageTrackingProvider:
    """Await a provider when needed and preserve the same usage contract."""

    def __init__(self, provider: Any) -> None:
        self.provider = provider
        self.last_usage = Usage(0, 0)

    async def implement(self, decision: Decision) -> dict[str, Any]:
        implementation = self.provider.implement
        if inspect.iscoroutinefunction(implementation) or inspect.iscoroutinefunction(
                getattr(implementation, "__call__", None)):
            result = implementation(decision)
        else:
            result = await asyncio.to_thread(implementation, decision)
        if inspect.isawaitable(result):
            result = await result
        self.last_usage = Usage(
            estimate_tokens(json.dumps({"action": decision.action, "arguments": decision.arguments}, sort_keys=True)),
            estimate_tokens(json.dumps(result, sort_keys=True)),
        )
        return result

