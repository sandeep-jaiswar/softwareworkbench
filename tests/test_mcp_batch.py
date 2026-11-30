from softwareworkbench.controls import ToolPolicy
from softwareworkbench.mcp import McpServer
from softwareworkbench.tools import ToolRegistry, ToolSpec


def test_mcp_batch_returns_only_non_notification_responses():
    registry = ToolRegistry(ToolPolicy(["echo"]))
    registry.register(ToolSpec("echo", "Echo", {"type": "object", "properties": {}, "required": []}, lambda _: "ok"))
    response = McpServer(registry).handle_message([
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        {"jsonrpc": "2.0", "method": "tools/list"},
    ])
    assert isinstance(response, list)
    assert [item["id"] for item in response] == [1]


def test_empty_mcp_batch_is_invalid():
    response = McpServer(ToolRegistry()).handle_message([])
    assert response["error"]["code"] == -32600


def test_malformed_batch_item_returns_invalid_request():
    response = McpServer(ToolRegistry()).handle_message([1])
    assert response[0]["error"]["code"] == -32600
