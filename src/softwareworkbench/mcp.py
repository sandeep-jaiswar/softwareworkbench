"""Minimal stateless MCP JSON-RPC server for the registered tool surface."""

from __future__ import annotations

import json
from typing import Any

from .runtime import canonical
from .tools import ToolRegistry


class McpServer:
    """Handle MCP tool requests without owning a transport.

    A stdio or Streamable HTTP adapter can pass decoded JSON-RPC messages to
    ``handle``. The server is stateless and keeps authorization in ToolRegistry.
    """

    def __init__(self, registry: ToolRegistry, *, name: str = "softwareworkbench", version: str = "0.1.0") -> None:
        self.registry = registry
        self.name = name
        self.version = version

    def handle(self, request: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(request, dict):
            return self._error(None, -32600, "Invalid Request")
        if (request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str)
                or ("id" in request and not self._valid_id(request["id"]))):
            return self._error(request.get("id"), -32600, "Invalid Request")
        request_id = request.get("id")
        method = request["method"]
        params = request.get("params", {})
        if method == "server/discover":
            result = {"serverInfo": {"name": self.name, "version": self.version},
                      "capabilities": {"tools": {}}}
        elif method == "tools/list":
            result = {"tools": self.registry.list_tools()}
        elif method == "tools/call":
            try:
                result = self._call(params)
            except (TypeError, ValueError):
                return self._error(request_id, -32602, "Invalid params")
        else:
            return self._error(request_id, -32601, "Method not found")
        if "id" not in request:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def handle_message(self, message: dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any] | list[dict[str, Any]] | None:
        if isinstance(message, list):
            if not message:
                return self._error(None, -32600, "Invalid Request")
            responses = [response for request in message if (response := self.handle(request)) is not None]
            return responses or None
        return self.handle(message)

    async def handle_async(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Handle one JSON-RPC request while awaiting async tool handlers."""
        if (not isinstance(request, dict) or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)
                or ("id" in request and not self._valid_id(request["id"]))):
            return self._error(None if not isinstance(request, dict) else request.get("id"), -32600, "Invalid Request")
        request_id = request.get("id")
        method = request["method"]
        params = request.get("params", {})
        if method == "server/discover":
            result = {"serverInfo": {"name": self.name, "version": self.version},
                      "capabilities": {"tools": {}}}
        elif method == "tools/list":
            result = {"tools": self.registry.list_tools()}
        elif method == "tools/call":
            try:
                result = await self._call_async(params)
            except (TypeError, ValueError):
                return self._error(request_id, -32602, "Invalid params")
        else:
            return self._error(request_id, -32601, "Method not found")
        if "id" not in request:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    async def handle_message_async(self, message: dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any] | list[dict[str, Any]] | None:
        if isinstance(message, list):
            if not message:
                return self._error(None, -32600, "Invalid Request")
            responses = []
            for request in message:
                response = await self.handle_async(request)
                if response is not None:
                    responses.append(response)
            return responses or None
        return await self.handle_async(message)

    def _call(self, params: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(params, dict):
            raise TypeError("tools/call params must be an object")
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise TypeError("tools/call requires a name and object arguments")
        self.registry.validate_arguments(name, arguments)
        result = self.registry.call_tool(name, arguments)
        if result.ok:
            return {"content": [{"type": "text", "text": canonical(result.output)}],
                    "structuredContent": result.output}
        return {"content": [{"type": "text", "text": result.error or "tool failed"}], "isError": True}

    async def _call_async(self, params: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(params, dict):
            raise TypeError("tools/call params must be an object")
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise TypeError("tools/call requires a name and object arguments")
        self.registry.validate_arguments(name, arguments)
        result = await self.registry.call_tool_async(name, arguments)
        if result.ok:
            return {"content": [{"type": "text", "text": canonical(result.output)}],
                    "structuredContent": result.output}
        return {"content": [{"type": "text", "text": result.error or "tool failed"}], "isError": True}

    def serve_stdio(self, reader: Any, writer: Any) -> None:
        """Serve one JSON-RPC message per UTF-8 line.

        The method owns no process and does not print diagnostics to stdout.
        A host can provide ``sys.stdin`` and ``sys.stdout`` or test streams.
        """
        for line in reader:
            if not line.strip():
                continue
            try:
                request = json.loads(line)
                response = self.handle_message(request)
            except json.JSONDecodeError:
                response = self._error(None, -32700, "Parse error")
            if response is not None:
                writer.write(canonical(response) + "\n")
                writer.flush()

    async def serve_stdio_async(self, reader: Any, writer: Any) -> None:
        """Serve newline-delimited JSON-RPC over async reader and writer objects."""
        for_line = reader.__aiter__()
        async for line in for_line:
            if not line.strip():
                continue
            try:
                response = await self.handle_message_async(json.loads(line))
            except json.JSONDecodeError:
                response = self._error(None, -32700, "Parse error")
            if response is not None:
                written = writer.write(canonical(response) + "\n")
                if hasattr(written, "__await__"):
                    await written
                flushed = writer.flush()
                if hasattr(flushed, "__await__"):
                    await flushed

    def handle_http(self, body: bytes, *, protocol_version: str | None = None) -> tuple[int, dict[str, str], bytes]:
        """Handle one Streamable HTTP JSON-RPC request without owning a web server."""
        if protocol_version is None:
            return 400, {"content-type": "application/json"}, json.dumps(
                self._error(None, -32600, "MCP protocol version is required")).encode()
        try:
            message = json.loads(body)
        except json.JSONDecodeError:
            return 400, {"content-type": "application/json"}, json.dumps(
                self._error(None, -32700, "Parse error")).encode()
        try:
            response = self.handle_message(message)
        except (TypeError, ValueError):
            return 400, {"content-type": "application/json"}, json.dumps(
                self._error(None, -32600, "Invalid JSON-RPC body")).encode()
        if response is None:
            return 202, {}, b""
        return 200, {"content-type": "application/json", "MCP-Protocol-Version": protocol_version}, canonical(response).encode()

    async def handle_http_async(self, body: bytes, *, protocol_version: str | None = None) -> tuple[int, dict[str, str], bytes]:
        """Handle one Streamable HTTP request with awaitable tool support."""
        if protocol_version is None:
            return 400, {"content-type": "application/json"}, json.dumps(
                self._error(None, -32600, "MCP protocol version is required")).encode()
        try:
            message = json.loads(body)
        except json.JSONDecodeError:
            return 400, {"content-type": "application/json"}, json.dumps(
                self._error(None, -32700, "Parse error")).encode()
        try:
            response = await self.handle_message_async(message)
        except (TypeError, ValueError):
            return 400, {"content-type": "application/json"}, json.dumps(
                self._error(None, -32600, "Invalid JSON-RPC body")).encode()
        if response is None:
            return 202, {}, b""
        return 200, {"content-type": "application/json", "MCP-Protocol-Version": protocol_version}, canonical(response).encode()

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    @staticmethod
    def _valid_id(request_id: Any) -> bool:
        return request_id is None or (isinstance(request_id, (str, int))
                                      and not isinstance(request_id, bool))

