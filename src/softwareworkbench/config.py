"""TOML configuration for deterministic SoftwareWorkbench construction."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tomllib

from .controls import TokenBudget


@dataclass(frozen=True)
class WorkbenchConfig:
    model: str = "Qwen/Qwen3-8B"
    policy_version: str = "rego-v1"
    input_tokens: int = 4096
    output_tokens: int = 1024
    max_attempts: int = 3
    tools: tuple[str, ...] = ()
    enforce_policy_version: bool = False
    event_log: str | None = None
    policy_engine: str = "fixture"
    opa_endpoint: str | None = None
    opa_policy_path: str = "softwareworkbench/decision"
    opa_policy_file: str | None = None
    opa_query: str = "data.softwareworkbench.decision.decision"
    opa_binary: str = "opa"
    opa_expected_digest: str | None = None
    provider_kind: str = "custom"
    provider_base_url: str | None = None
    provider_api_key_env: str | None = None
    odrl_policies: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_toml(cls, path: str | Path) -> "WorkbenchConfig":
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        runtime = data.get("runtime", {})
        budget = runtime.get("token_budget", {})
        tools = tuple(sorted(set(runtime.get("tools", []))))
        event_log = runtime.get("event_log")
        if event_log is not None:
            event_log_path = Path(str(event_log))
            if not event_log_path.is_absolute():
                event_log = str((Path(path).parent / event_log_path).resolve())
        policy = data.get("policy", {})
        provider = data.get("provider", {})
        odrl_policies = data.get("odrl", {}).get("policies", {})
        if not isinstance(odrl_policies, dict):
            raise ValueError("odrl.policies must be a table")
        opa_policy_file = policy.get("file")
        if opa_policy_file is not None:
            opa_policy_path = Path(str(opa_policy_file))
            if not opa_policy_path.is_absolute():
                opa_policy_file = str((Path(path).parent / opa_policy_path).resolve())
        return cls(
            model=str(runtime.get("model", cls.model)),
            policy_version=str(runtime.get("policy_version", cls.policy_version)),
            input_tokens=int(budget.get("input", cls.input_tokens)),
            output_tokens=int(budget.get("output", cls.output_tokens)),
            max_attempts=int(runtime.get("max_attempts", cls.max_attempts)),
            tools=tools,
            enforce_policy_version=bool(runtime.get("enforce_policy_version", cls.enforce_policy_version)),
            event_log=str(event_log) if event_log is not None else None,
            policy_engine=str(policy.get("engine", cls.policy_engine)),
            opa_endpoint=str(policy["endpoint"]) if "endpoint" in policy else None,
            opa_policy_path=str(policy.get("path", cls.opa_policy_path)),
            opa_policy_file=str(opa_policy_file) if opa_policy_file is not None else None,
            opa_query=str(policy.get("query", cls.opa_query)),
            opa_binary=str(policy.get("binary", cls.opa_binary)),
            opa_expected_digest=str(policy["expected_digest"]) if "expected_digest" in policy else None,
            provider_kind=str(provider.get("kind", cls.provider_kind)),
            provider_base_url=str(provider["base_url"]) if "base_url" in provider else None,
            provider_api_key_env=str(provider["api_key_env"]) if "api_key_env" in provider else None,
            odrl_policies=dict(odrl_policies),
        )

    @property
    def token_budget(self) -> TokenBudget:
        return TokenBudget(self.input_tokens, self.output_tokens)

