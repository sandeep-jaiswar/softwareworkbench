"""TOML configuration for deterministic SoftwareWorkbench construction."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tomllib

from .controls import TokenBudget


def _table(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a table")
    return value


def _string(value: object, name: str, default: str | None = None) -> str | None:
    if value is None and default is not None:
        return default
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    return value


def _integer(value: object, name: str, default: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    return value


def _boolean(value: object, name: str, default: bool) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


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
        runtime = _table(data.get("runtime", {}), "runtime")
        budget = _table(runtime.get("token_budget", {}), "runtime.token_budget")
        raw_tools = runtime.get("tools", [])
        if not isinstance(raw_tools, list) or any(not isinstance(item, str) or not item for item in raw_tools):
            raise ValueError("runtime.tools must be a list of non-empty strings")
        tools = tuple(sorted(set(raw_tools)))
        event_log = runtime.get("event_log")
        if event_log is not None:
            event_log_path = Path(_string(event_log, "runtime.event_log"))
            if not event_log_path.is_absolute():
                event_log = str((Path(path).parent / event_log_path).resolve())
        policy = _table(data.get("policy", {}), "policy")
        provider = _table(data.get("provider", {}), "provider")
        odrl = _table(data.get("odrl", {}), "odrl")
        odrl_policies = odrl.get("policies", {})
        if not isinstance(odrl_policies, dict):
            raise ValueError("odrl.policies must be a table")
        opa_policy_file = policy.get("file")
        if opa_policy_file is not None:
            opa_policy_path = Path(_string(opa_policy_file, "policy.file"))
            if not opa_policy_path.is_absolute():
                opa_policy_file = str((Path(path).parent / opa_policy_path).resolve())
        return cls(
            model=_string(runtime.get("model"), "runtime.model", cls.model),
            policy_version=_string(runtime.get("policy_version"), "runtime.policy_version", cls.policy_version),
            input_tokens=_integer(budget.get("input"), "runtime.token_budget.input", cls.input_tokens),
            output_tokens=_integer(budget.get("output"), "runtime.token_budget.output", cls.output_tokens),
            max_attempts=_integer(runtime.get("max_attempts"), "runtime.max_attempts", cls.max_attempts),
            tools=tools,
            enforce_policy_version=_boolean(runtime.get("enforce_policy_version"),
                                            "runtime.enforce_policy_version", cls.enforce_policy_version),
            event_log=event_log if event_log is None else _string(event_log, "runtime.event_log"),
            policy_engine=_string(policy.get("engine"), "policy.engine", cls.policy_engine),
            opa_endpoint=_string(policy.get("endpoint"), "policy.endpoint") if "endpoint" in policy else None,
            opa_policy_path=_string(policy.get("path"), "policy.path", cls.opa_policy_path),
            opa_policy_file=opa_policy_file if opa_policy_file is None else _string(opa_policy_file, "policy.file"),
            opa_query=_string(policy.get("query"), "policy.query", cls.opa_query),
            opa_binary=_string(policy.get("binary"), "policy.binary", cls.opa_binary),
            opa_expected_digest=_string(policy.get("expected_digest"), "policy.expected_digest")
            if "expected_digest" in policy else None,
            provider_kind=_string(provider.get("kind"), "provider.kind", cls.provider_kind),
            provider_base_url=_string(provider.get("base_url"), "provider.base_url")
            if "base_url" in provider else None,
            provider_api_key_env=_string(provider.get("api_key_env"), "provider.api_key_env")
            if "api_key_env" in provider else None,
            odrl_policies=dict(odrl_policies),
        )

    @property
    def token_budget(self) -> TokenBudget:
        return TokenBudget(self.input_tokens, self.output_tokens)

