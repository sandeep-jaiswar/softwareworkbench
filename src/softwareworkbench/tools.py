"""Controlled tool protocol with MCP-style list and call operations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping
import inspect

from .controls import ToolPolicy
from .healing import FailureInfo, classify_failure
from .runtime import Event, canonical


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Mapping[str, Any]
    handler: Callable[[dict[str, Any]], Any]
    input_model: Any | None = None
    output_model: Any | None = None

    def public(self) -> dict[str, Any]:
        schema = dict(self.input_schema)
        schema_factory = getattr(self.input_model, "model_json_schema", None)
        if schema_factory is None:
            schema_factory = getattr(self.input_model, "schema", None)
        if callable(schema_factory):
            generated = schema_factory()
            if isinstance(generated, dict):
                schema = generated
        return {"name": self.name, "description": self.description,
                "inputSchema": schema}


@dataclass(frozen=True)
class ToolResult:
    name: str
    ok: bool
    output: Any = None
    error: str | None = None
    error_code: str | None = None
    retryable: bool | None = None
    suggested_repair: str | None = None

    def as_dict(self) -> dict[str, Any]:
        result = {"name": self.name, "ok": self.ok}
        if self.ok:
            result["output"] = self.output
        else:
            result["error"] = self.error
            if self.error_code is not None:
                result["error_code"] = self.error_code
            if self.retryable is not None:
                result["retryable"] = self.retryable
            if self.suggested_repair is not None:
                result["suggested_repair"] = self.suggested_repair
        return result


class ToolExecutionError(RuntimeError):
    """A tool failure that preserves its stable repair classification."""

    def __init__(self, failure: FailureInfo) -> None:
        super().__init__(failure.code)
        self.failure_info = failure


class ToolRegistry:
    def __init__(self, policy: ToolPolicy | None = None, *, semantic: Any | None = None,
                 odrl_policies: Mapping[str, Any] | None = None,
                 event_sink: Callable[[Event], Any] | None = None) -> None:
        self.policy = policy or ToolPolicy()
        self.semantic = semantic
        self.odrl_policies = dict(odrl_policies or {})
        self.event_sink = event_sink
        self._tools: dict[str, ToolSpec] = {}

    def _emit(self, kind: str, payload: dict[str, Any]) -> None:
        if self.event_sink is not None:
            result = self.event_sink(Event(kind, payload))
            if inspect.isawaitable(result):
                try:
                    import asyncio
                    asyncio.get_running_loop().create_task(result)
                except RuntimeError:
                    result.close()

    @staticmethod
    def _event_value(value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, dict):
            return {str(key): ToolRegistry._event_value(item)
                    for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
        if isinstance(value, (list, tuple)):
            return [ToolRegistry._event_value(item) for item in value]
        dumper = getattr(value, "model_dump", None) or getattr(value, "dict", None)
        if callable(dumper):
            try:
                return ToolRegistry._event_value(dumper(mode="json"))
            except TypeError:
                return ToolRegistry._event_value(dumper())
        serializer = getattr(value, "serialize", None)
        if callable(serializer):
            try:
                serialized = serializer(format="json")
            except (TypeError, ValueError):
                serialized = serializer()
            return serialized.decode() if isinstance(serialized, bytes) else str(serialized)
        return {"type": f"{type(value).__module__}.{type(value).__qualname__}"}

    async def _emit_async(self, kind: str, payload: dict[str, Any]) -> None:
        if self.event_sink is not None:
            result = self.event_sink(Event(kind, payload))
            if inspect.isawaitable(result):
                await result

    def register(self, spec: ToolSpec) -> None:
        if not spec.name or spec.name in self._tools:
            raise ValueError(f"invalid or duplicate tool: {spec.name}")
        self._tools[spec.name] = spec

    def list_tools(self) -> list[dict[str, Any]]:
        return [self._tools[name].public() for name in sorted(self._tools)]

    def authorize(self, name: str, arguments: dict[str, Any]) -> None:
        """Apply the shared allow-list and ODRL gate without executing a tool."""
        self.policy.authorize(name)
        if name in self.odrl_policies:
            if self.semantic is None or not self.semantic.odrl_authorize(
                    {"tool": name, "arguments": arguments}, self.odrl_policies[name]):
                raise PermissionError(f"ODRL policy denied tool: {name}")

    async def authorize_async(self, name: str, arguments: dict[str, Any]) -> None:
        """Apply authorization without running a synchronous ODRL engine on the loop."""
        import asyncio

        self.policy.authorize(name)
        if name not in self.odrl_policies:
            return
        if self.semantic is None:
            raise PermissionError(f"ODRL policy denied tool: {name}")
        authorize = self.semantic.odrl_authorize
        if inspect.iscoroutinefunction(authorize) or inspect.iscoroutinefunction(
                getattr(authorize, "__call__", None)):
            allowed = authorize({"tool": name, "arguments": arguments}, self.odrl_policies[name])
            if inspect.isawaitable(allowed):
                allowed = await allowed
        else:
            allowed = await asyncio.to_thread(
                authorize, {"tool": name, "arguments": arguments}, self.odrl_policies[name])
        if inspect.isawaitable(allowed):
            allowed = await allowed
        if not allowed:
            raise PermissionError(f"ODRL policy denied tool: {name}")

    def validate_arguments(self, name: str, arguments: dict[str, Any]) -> None:
        """Validate a tool call without authorization or handler execution."""
        try:
            spec = self._tools[name]
        except KeyError as exc:
            raise ValueError(f"unknown tool: {name}") from exc
        self._validate(spec.input_schema, arguments, spec.input_model)

    def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        self._emit("tool.called", {"name": name, "arguments": self._event_value(arguments)})
        try:
            self.authorize(name, arguments)
            spec = self._tools[name]
            self._validate(spec.input_schema, arguments, spec.input_model)
            output = spec.handler(arguments)
            self._validate_model(spec.output_model, output)
            output = self._normalize_output(spec.output_model, output)
            canonical(output)
            result = ToolResult(name, True, output=output)
            self._emit("tool.succeeded", result.as_dict())
            return result
        except Exception as exc:
            failure = classify_failure(exc)
            result = ToolResult(name, False, error=type(exc).__name__,
                                error_code=failure.code, retryable=failure.retryable,
                                suggested_repair=failure.repair)
            self._emit("tool.failed", result.as_dict())
            return result

    async def call_tool_async(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Call a registered tool while awaiting an async handler when needed."""
        import asyncio

        await self._emit_async("tool.called", {
            "name": name, "arguments": self._event_value(arguments),
        })
        try:
            await self.authorize_async(name, arguments)
            spec = self._tools[name]
            self._validate(spec.input_schema, arguments, spec.input_model)
            if inspect.iscoroutinefunction(spec.handler) or inspect.iscoroutinefunction(
                    getattr(spec.handler, "__call__", None)):
                output = spec.handler(arguments)
            else:
                output = await asyncio.to_thread(spec.handler, arguments)
            if inspect.isawaitable(output):
                output = await output
            self._validate_model(spec.output_model, output)
            output = self._normalize_output(spec.output_model, output)
            canonical(output)
            result = ToolResult(name, True, output=output)
            await self._emit_async("tool.succeeded", result.as_dict())
            return result
        except Exception as exc:
            failure = classify_failure(exc)
            result = ToolResult(name, False, error=type(exc).__name__,
                                error_code=failure.code, retryable=failure.retryable,
                                suggested_repair=failure.repair)
            await self._emit_async("tool.failed", result.as_dict())
            return result

    @staticmethod
    def _validate(schema: Mapping[str, Any], arguments: dict[str, Any], model: Any | None = None) -> None:
        if not isinstance(arguments, dict):
            raise TypeError("tool arguments must be an object")
        ToolRegistry._validate_model(model, arguments)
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

    @staticmethod
    def _validate_model(model: Any | None, value: Any) -> None:
        if model is None:
            return
        validator = getattr(model, "model_validate", None) or getattr(model, "parse_obj", None)
        if validator is None:
            raise TypeError("tool model must provide Pydantic model_validate or parse_obj")
        validator(value)

    @staticmethod
    def _normalize_output(model: Any | None, value: Any) -> Any:
        if model is None:
            return value
        dumper = getattr(value, "model_dump", None) or getattr(value, "dict", None)
        if callable(dumper):
            try:
                return dumper(mode="json")
            except TypeError:
                return dumper()
        return value

