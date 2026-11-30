"""TOML configuration for deterministic SoftwareWorkbench construction."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib

from .controls import TokenBudget


@dataclass(frozen=True)
class WorkbenchConfig:
    model: str = "Qwen/Qwen3-8B"
    policy_version: str = "rego-v1"
    input_tokens: int = 4096
    output_tokens: int = 1024
    tools: tuple[str, ...] = ()
    enforce_policy_version: bool = False
    event_log: str | None = None

    @classmethod
    def from_toml(cls, path: str | Path) -> "WorkbenchConfig":
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        runtime = data.get("runtime", {})
        budget = runtime.get("token_budget", {})
        tools = tuple(sorted(set(runtime.get("tools", []))))
        event_log = runtime.get("event_log")
        return cls(str(runtime.get("model", cls.model)), str(runtime.get("policy_version", cls.policy_version)),
                   int(budget.get("input", cls.input_tokens)), int(budget.get("output", cls.output_tokens)), tools,
                   bool(runtime.get("enforce_policy_version", cls.enforce_policy_version)),
                   str(event_log) if event_log is not None else None)

    @property
    def token_budget(self) -> TokenBudget:
        return TokenBudget(self.input_tokens, self.output_tokens)

