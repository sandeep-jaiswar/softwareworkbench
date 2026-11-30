from io import StringIO
import json

from softwareworkbench.controls import ToolPolicy
from softwareworkbench.mcp import McpServer
from softwareworkbench.tools import ToolRegistry, ToolSpec


def test_stdio_transport_handles_requests_and_notifications():
    registry = ToolRegistry(ToolPolicy(["echo"]))
    registry.register(ToolSpec("echo", "Echo", {"type": "object", "properties": {}, "required": []}, lambda _: "ok"))
    server = McpServer(registry)
    reader = StringIO('\n'.join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "echo", "arguments": {}}}),
        json.dumps({"jsonrpc": "2.0", "method": "tools/list"}),
    ]) + "\n")
    writer = StringIO()
    server.serve_stdio(reader, writer)
    responses = [json.loads(line) for line in writer.getvalue().splitlines()]
    assert len(responses) == 1
    assert responses[0]["id"] == 1
    assert responses[0]["result"]["structuredContent"] == "ok"
