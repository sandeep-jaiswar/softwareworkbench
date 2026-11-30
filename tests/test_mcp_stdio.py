from io import StringIO
import json
import asyncio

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


def test_stdio_transport_returns_parse_error_for_malformed_json():
    server = McpServer(ToolRegistry())
    reader = StringIO("{\n")
    writer = StringIO()
    server.serve_stdio(reader, writer)
    assert json.loads(writer.getvalue())["error"]["code"] == -32700


def test_async_stdio_transport_handles_requests_and_notifications():
    class Reader:
        def __aiter__(self):
            self.lines = iter([
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
                json.dumps({"jsonrpc": "2.0", "method": "tools/list"}),
            ])
            return self

        async def __anext__(self):
            try:
                return next(self.lines) + "\n"
            except StopIteration:
                raise StopAsyncIteration

    class Writer:
        def __init__(self):
            self.lines = []

        async def write(self, value):
            self.lines.append(value)

        async def flush(self):
            return None

    async def run():
        registry = ToolRegistry(ToolPolicy(["echo"]))
        registry.register(ToolSpec("echo", "Echo", {"type": "object", "properties": {}, "required": []}, lambda _: "ok"))
        writer = Writer()
        await McpServer(registry).serve_stdio_async(Reader(), writer)
        return writer.lines

    lines = asyncio.run(run())
    assert len(lines) == 1
    assert json.loads(lines[0])["id"] == 1
