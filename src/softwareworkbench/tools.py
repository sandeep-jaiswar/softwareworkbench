"""Controlled tool protocol with MCP-style list and call operations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .controls import ToolPolicy
from .runtime import canonical


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Mapping[str, Any]
    handler: Callable[[dict[str, Any]], Any]

    def public(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description,
                "inputSchema": dict(self.input_schema)}


@dataclass(frozen=True)
class ToolResult:
    name: str
    ok: bool
    output: Any = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        result = {"name": self.name, "ok": self.ok}
        if self.ok:
            result["output"] = self.output
        else:
            result["error"] = self.error
        return result


class ToolRegistry:
    def __init__(self, policy: ToolPolicy | None = None, *, semantic: Any | None = None,
                 odrl_policies: Mapping[str, Any] | None = None) -> None:
        self.policy = policy or ToolPolicy()
        self.semantic = semantic
        self.odrl_policies = dict(odrl_policies or {})
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if not spec.name or spec.name in self._tools:
            raise ValueError(f"invalid or duplicate tool: {spec.name}")
        self._tools[spec.name] = spec

    def list_tools(self) -> list[dict[str, Any]]:
        return [self._tools[name].public() for name in sorted(self._tools)]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        try:
            self.policy.authorize(name)
            if name in self.odrl_policies:
                if self.semantic is None or not self.semantic.odrl_authorize(
                        {"tool": name, "arguments": arguments}, self.odrl_policies[name]):
                    raise PermissionError(f"ODRL policy denied tool: {name}")
            spec = self._tools[name]
            self._validate(spec.input_schema, arguments)
            output = spec.handler(arguments)
            canonical(output)
            return ToolResult(name, True, output=output)
        except Exception as exc:
            return ToolResult(name, False, error=type(exc).__name__)

    @staticmethod
    def _validate(schema: Mapping[str, Any], arguments: dict[str, Any]) -> None:
        if not isinstance(arguments, dict):
            raise TypeError("tool arguments must be an object")
        required = schema.get("required", [])
        missing = [key for key in required if key not in arguments]
        if missing:
            raise ValueError(f"missing tool arguments: {sorted(missing)}")
        properties = schema.get("properties", {})
        for key, value in arguments.items():
            if key not in properties:
                raise ValueError(f"unexpected tool argument: {key}")
            expected = properties[key].get("type")
            valid = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict, "array": list}.get(expected)
            if valid is not None and (not isinstance(value, valid) or (expected == "integer" and isinstance(value, bool))):
                raise TypeError(f"invalid type for tool argument: {key}")

