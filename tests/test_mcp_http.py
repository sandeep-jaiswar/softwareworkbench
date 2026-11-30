import json
import asyncio

from softwareworkbench.controls import ToolPolicy
from softwareworkbench.mcp import McpServer
from softwareworkbench.tools import ToolRegistry, ToolSpec


def server():
    registry = ToolRegistry(ToolPolicy(["echo"]))
    registry.register(ToolSpec("echo", "Echo", {"type": "object", "properties": {}, "required": []}, lambda _: "ok"))
    return McpServer(registry)


def test_mcp_http_returns_json_rpc_response():
    status, headers, body = server().handle_http(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(), protocol_version="2026-07-28")
    assert status == 200
    assert headers["MCP-Protocol-Version"] == "2026-07-28"
    assert json.loads(body)["result"]["tools"][0]["name"] == "echo"


def test_mcp_http_rejects_missing_version_and_supports_notifications():
    status, _, _ = server().handle_http(b"{}")
    assert status == 400
    status, _, body = server().handle_http(json.dumps({"jsonrpc": "2.0", "method": "tools/list"}).encode(), protocol_version="2026-07-28")
    assert status == 202 and body == b""


def test_mcp_http_returns_json_parse_error_for_malformed_json():
    status, _, body = server().handle_http(b"{", protocol_version="2026-07-28")
    assert status == 400
    assert json.loads(body)["error"]["code"] == -32700


def test_mcp_async_http_supports_async_tool_handler():
    async def run():
        registry = ToolRegistry(ToolPolicy(["echo"]))

        async def echo(_):
            return "ok"

        registry.register(ToolSpec("echo", "Echo", {
            "type": "object", "properties": {}, "required": []
        }, echo))
        return await McpServer(registry).handle_http_async(
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "echo", "arguments": {}}}).encode(),
            protocol_version="2026-07-28")

    status, headers, body = asyncio.run(run())
    assert status == 200
    assert headers["MCP-Protocol-Version"] == "2026-07-28"
    assert json.loads(body)["result"]["structuredContent"] == "ok"
