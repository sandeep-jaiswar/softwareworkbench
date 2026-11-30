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


def test_tool_registry_can_enforce_odrl_policy():
    class Semantic:
        def odrl_authorize(self, request, policy):
            return request["arguments"].get("allowed") is True

    tools = ToolRegistry(ToolPolicy(["add"]), semantic=Semantic(), odrl_policies={
        "add": {"permission": [{"tool": "add"}]},
    })
    tools.register(ToolSpec("add", "Add", {"type": "object", "properties": {"allowed": {"type": "boolean"}}, "required": ["allowed"]}, lambda _: 1))
    assert tools.call_tool("add", {"allowed": False}).error == "PermissionError"
    assert tools.call_tool("add", {"allowed": True}).ok is True


def test_tool_registry_supports_pydantic_compatible_models():
    class Input:
        @classmethod
        def model_validate(cls, value):
            if not isinstance(value.get("query"), str):
                raise ValueError("query must be text")
            return cls()

    class Output:
        @classmethod
        def model_validate(cls, value):
            if not isinstance(value.get("answer"), str):
                raise ValueError("answer must be text")
            return cls()

    tools = ToolRegistry(ToolPolicy(["search"]))
    tools.register(ToolSpec("search", "Search", {
        "type": "object", "properties": {"query": {"type": "string"}},
        "required": ["query"]
    }, lambda args: {"answer": args["query"]}, Input, Output))
    assert tools.call_tool("search", {"query": "workbench"}).ok
    assert not tools.call_tool("search", {"query": 3}).ok


def test_tool_registry_serializes_validated_model_output():
    class Output:
        @classmethod
        def model_validate(cls, value):
            return value if isinstance(value, cls) else cls()

        def model_dump(self, mode="python"):
            return {"answer": "ok"}

    tools = ToolRegistry(ToolPolicy(["model"]))
    tools.register(ToolSpec("model", "Model", {
        "type": "object", "properties": {}, "required": []
    }, lambda _: Output(), output_model=Output))
    result = tools.call_tool("model", {})
    assert result.ok and result.output == {"answer": "ok"}


def test_tool_discovery_uses_pydantic_schema_when_available():
    class Input:
        @classmethod
        def model_validate(cls, value):
            return cls()

        @classmethod
        def model_json_schema(cls):
            return {"type": "object", "properties": {"query": {"type": "string"}}}

    tools = ToolRegistry(ToolPolicy(["search"]))
    tools.register(ToolSpec("search", "Search", {"type": "object"}, lambda _: "ok", Input))
    assert tools.list_tools()[0]["inputSchema"]["properties"]["query"]["type"] == "string"


def test_async_tool_call_offloads_synchronous_handler():
    import asyncio
    import threading

    loop_thread = threading.get_ident()
    handler_thread = []
    tools = ToolRegistry(ToolPolicy(["probe"]))
    tools.register(ToolSpec("probe", "Probe", {
        "type": "object", "properties": {}, "required": []
    }, lambda _: handler_thread.append(threading.get_ident()) or 3))

    async def call():
        return await tools.call_tool_async("probe", {})

    result = asyncio.run(call())
    assert result.output == 3
    assert handler_thread[0] != loop_thread


def test_async_tool_authorization_offloads_synchronous_odrl_engine():
    import asyncio
    import threading

    loop_thread = threading.get_ident()
    odrl_thread = []

    class Semantic:
        def odrl_authorize(self, request, policy):
            odrl_thread.append(threading.get_ident())
            return True

    tools = ToolRegistry(ToolPolicy(["probe"]), semantic=Semantic(),
                         odrl_policies={"probe": {"permission": [{}]}})
    tools.register(ToolSpec("probe", "Probe", {
        "type": "object", "properties": {}, "required": []
    }, lambda _: "ok"))
    assert asyncio.run(tools.call_tool_async("probe", {})).ok
    assert odrl_thread[0] != loop_thread


def test_async_tool_authorization_awaits_hybrid_odrl_result():
    import asyncio

    class Semantic:
        def odrl_authorize(self, request, policy):
            async def result():
                return True
            return result()

    tools = ToolRegistry(ToolPolicy(["probe"]), semantic=Semantic(),
                         odrl_policies={"probe": {"permission": [{}]}})
    tools.register(ToolSpec("probe", "Probe", {
        "type": "object", "properties": {}, "required": []
    }, lambda _: "ok"))
    assert asyncio.run(tools.call_tool_async("probe", {})).ok
