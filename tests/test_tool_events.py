from softwareworkbench.runtime import EventLog
from softwareworkbench.tools import ToolRegistry, ToolSpec
from softwareworkbench.controls import ToolPolicy


def test_tool_registry_emits_lifecycle_events():
    log = EventLog()
    registry = ToolRegistry(ToolPolicy(["echo"]), event_sink=log.append)
    registry.register(ToolSpec("echo", "Echo", {"type": "object", "properties": {}, "required": []}, lambda _: "ok"))
    registry.call_tool("echo", {})
    assert [event.kind for event in log.all()] == ["tool.called", "tool.succeeded"]
