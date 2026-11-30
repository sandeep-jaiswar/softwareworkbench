"""Deterministic provider usage accounting."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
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

