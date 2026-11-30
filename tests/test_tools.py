from softwareworkbench.controls import ToolPolicy
from softwareworkbench.tools import ToolRegistry, ToolSpec


def registry():
    tools = ToolRegistry(ToolPolicy(["add"]))
    tools.register(ToolSpec("add", "Add two numbers", {
        "type": "object", "required": ["a", "b"],
        "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
    }, lambda args: args["a"] + args["b"]))
    return tools


def test_tool_registry_is_sorted_and_schema_driven():
    tools = registry()
    assert tools.list_tools()[0]["name"] == "add"
    assert tools.call_tool("add", {"a": 2, "b": 3}).as_dict()["output"] == 5


def test_tool_registry_rejects_unauthorized_and_invalid_calls():
    tools = registry()
    assert tools.call_tool("shell", {}).error == "PermissionError"
    assert tools.call_tool("add", {"a": 1}).error == "ValueError"
    assert tools.call_tool("add", {"a": True, "b": 1}).error == "TypeError"
