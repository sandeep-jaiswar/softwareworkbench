from softwareworkbench.controls import ToolPolicy
from softwareworkbench.mcp import McpServer
from softwareworkbench.tools import ToolRegistry, ToolSpec


def server():
    registry = ToolRegistry(ToolPolicy(["echo"]))
    registry.register(ToolSpec("echo", "Echo input", {
        "type": "object", "required": ["value"],
        "properties": {"value": {"type": "string"}},
    }, lambda args: {"value": args["value"]}))
    return McpServer(registry)


def test_mcp_discovery_and_tools_list():
    mcp = server()
    assert mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "server/discover"})["result"]["capabilities"] == {"tools": {}}
    assert mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"][0]["name"] == "echo"


def test_mcp_tool_call_returns_structured_content():
    response = server().handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                "params": {"name": "echo", "arguments": {"value": "ok"}}})
    assert response["result"]["structuredContent"] == {"value": "ok"}
    assert response["result"]["content"][0]["type"] == "text"


def test_mcp_errors_are_json_rpc_errors_and_tool_failures_are_results():
    mcp = server()
    assert mcp.handle({"jsonrpc": "2.0", "id": 4, "method": "unknown"})["error"]["code"] == -32601
    response = mcp.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                           "params": {"name": "echo", "arguments": {}}})
    assert response["error"]["code"] == -32602


def test_mcp_rejects_invalid_tool_call_params():
    response = server().handle({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                                "params": {"name": "echo", "arguments": []}})
    assert response["error"]["code"] == -32602


def test_mcp_rejects_invalid_json_rpc_method_and_id_types():
    mcp = server()
    assert mcp.handle({"jsonrpc": "2.0", "id": True, "method": "tools/list"})["error"]["code"] == -32600
    assert mcp.handle({"jsonrpc": "2.0", "id": 1, "method": ["tools/list"]})["error"]["code"] == -32600


def test_mcp_rejects_schema_invalid_call_before_handler_execution():
    called = []
    registry = ToolRegistry(ToolPolicy(["echo"]))
    registry.register(ToolSpec("echo", "Echo", {
        "type": "object", "properties": {"value": {"type": "string"}},
        "required": ["value"],
    }, lambda args: called.append(args)))
    response = McpServer(registry).handle({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "echo", "arguments": {"value": 3}},
    })
    assert response["error"]["code"] == -32602
    assert called == []
import asyncio



def test_mcp_async_handler_uses_async_json_rpc_boundary():
    async def run():
        registry = ToolRegistry(ToolPolicy(["echo"]))

        async def echo(_):
            return {"value": "ok"}

        registry.register(ToolSpec("echo", "Echo", {
            "type": "object", "properties": {}, "required": []
        }, echo))
        return await McpServer(registry).handle_async({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "echo", "arguments": {}}})

    response = asyncio.run(run())
    assert response["result"]["structuredContent"] == {"value": "ok"}
