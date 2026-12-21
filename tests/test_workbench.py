import pytest

from softwareworkbench.runtime import EventLog
from softwareworkbench.tools import ToolSpec
from softwareworkbench.workbench import SoftwareWorkbench


class Provider:
    def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


def test_workbench_composes_run_tools_mcp_and_replay():
    workbench = SoftwareWorkbench(Provider(), log=EventLog(), allowed_tools=("echo",))
    workbench.register_tool(ToolSpec("echo", "Echo", {"type": "object", "properties": {}, "required": []}, lambda _: "ok"))
    state = workbench.run("goal")
    assert state.completed
    assert workbench.replay().facts == state.facts
    names = {tool["name"] for tool in workbench.mcp_server().handle(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
    assert {"echo", "pydantic.validate", "prov-o.provenance"} <= names


def test_workbench_has_langgraph_composition_constructor():
    class Graph:
        def invoke(self, state):
            return {"action": "finish", "arguments": {},
                    "rationale": "Graph completed.", "policy_version": "rego-v1"}

    workbench = SoftwareWorkbench.from_langgraph(Provider(), Graph())
    assert workbench.run("goal").completed


def test_workbench_has_langchain_composition_constructor():
    class Runnable:
        def invoke(self, state):
            return {"action": "finish", "arguments": {},
                    "rationale": "Runnable completed.", "policy_version": "rego-v1"}

    workbench = SoftwareWorkbench.from_langchain(Provider(), Runnable())
    assert workbench.run("goal").completed


def test_workbench_has_opa_composition_constructors():
    http = SoftwareWorkbench.from_opa_http(Provider(), "http://opa")
    cli = SoftwareWorkbench.from_opa_cli(Provider(), "policy.rego")
    assert http.engine.__class__.__name__ == "OpaHttpDecisionEngine"
    assert cli.engine.__class__.__name__ == "OpaCliDecisionEngine"


def test_opa_http_constructor_accepts_custom_transport():
    transport = lambda url, body: b"{}"
    workbench = SoftwareWorkbench.from_opa_http(Provider(), "http://opa", transport=transport)
    assert workbench.engine.transport is transport


def test_workbench_binds_tool_decisions_to_registered_tools():
    class Engine:
        def decide(self, state):
            if "output" not in state.facts:
                from softwareworkbench.runtime import Decision
                return Decision("tool", {"name": "echo", "arguments": {}},
                                "Use the registered tool.", "rego-v1")
            from softwareworkbench.runtime import Decision
            return Decision("finish", {}, "The tool completed.", "rego-v1")

    workbench = SoftwareWorkbench(Provider(), engine=Engine(), allowed_tools=("echo",))
    workbench.register_tool(ToolSpec("echo", "Echo", {
        "type": "object", "properties": {}, "required": []
    }, lambda _: {"seen": True}))
    state = workbench.run("goal")
    assert state.completed and state.facts["output"] == {"seen": True}
    assert [event.kind for event in workbench.log.all()] == [
        "run.started", "decision.made", "tool.called", "tool.succeeded",
        "effect.succeeded", "decision.made", "run.completed",
    ]


def test_tool_decision_requires_name_and_object_arguments():
    from softwareworkbench.runtime import validate_decision, Decision
    import pytest

    with pytest.raises(ValueError):
        validate_decision(Decision("tool", {"arguments": {}}, "Use tool."))
    with pytest.raises(TypeError):
        validate_decision(Decision("tool", {"name": "echo", "arguments": []}, "Use tool."))


def test_semantic_tools_use_the_registered_boundary():
    workbench = SoftwareWorkbench(Provider(), allowed_tools=("odrl.authorize",))
    result = workbench.call_tool("odrl.authorize", {"request": {"id": 1}, "policy": {}})
    assert result.ok and result.output is False
    assert [event.kind for event in workbench.log.all()] == ["tool.called", "tool.succeeded"]


def test_workbench_can_enforce_provider_result_contract():
    from softwareworkbench.verification import ResultVerifier

    class UnreliableProvider:
        def implement(self, decision):
            return {"unexpected": True}

    workbench = SoftwareWorkbench(UnreliableProvider(), result_verifier=ResultVerifier({"answer": str}))
    state = workbench.run("goal")
    assert not state.completed
    assert [event.kind for event in workbench.log.all()].count("effect.failed") == 3


def test_workbench_result_verification_preserves_provider_identity():
    from softwareworkbench.verification import ResultVerifier

    workbench = SoftwareWorkbench(Provider(), result_verifier=ResultVerifier({"answer": str}))
    workbench.run("goal")
    assert all(event.payload["provider"] == "Provider" for event in workbench.log.all()
               if event.kind == "effect.succeeded")


def test_workbench_verifier_keeps_one_run_id_across_events():
    from softwareworkbench.verification import ResultVerifier

    workbench = SoftwareWorkbench(Provider(), result_verifier=ResultVerifier({"answer": str}))
    workbench.run("goal")
    run_ids = {event.payload["run_id"] for event in workbench.log.all()
               if "run_id" in event.payload}
    assert len(run_ids) == 1


def test_workbench_binds_tool_events_to_its_log_and_bus():
    workbench = SoftwareWorkbench(Provider(), allowed_tools=("echo",))
    received = []
    workbench.bus.subscribe(received.append)
    workbench.register_tool(ToolSpec("echo", "Echo", {
        "type": "object", "properties": {}, "required": []
    }, lambda _: "ok"))
    assert workbench.call_tool("echo", {}).ok
    assert [event.kind for event in workbench.log.all()] == ["tool.called", "tool.succeeded"]
    assert [event.kind for event in received] == ["tool.called", "tool.succeeded"]


def test_workbench_binds_odrl_policies_to_registered_tools():
    workbench = SoftwareWorkbench(
        Provider(), allowed_tools=("echo",),
        odrl_policies={"echo": {"permission": [{"tool": "echo", "arguments": {"allowed": True}}]}},
    )
    workbench.register_tool(ToolSpec("echo", "Echo", {
        "type": "object", "properties": {"allowed": {"type": "boolean"}},
        "required": ["allowed"],
    }, lambda _: "ok"))
    assert workbench.call_tool("echo", {"allowed": False}).error == "PermissionError"
    assert workbench.call_tool("echo", {"allowed": True}).ok


def test_workbench_tool_events_include_active_run_id():
    workbench = SoftwareWorkbench(Provider(), allowed_tools=("echo",))
    workbench.register_tool(ToolSpec("echo", "Echo", {
        "type": "object", "properties": {}, "required": []
    }, lambda _: "ok"))
    workbench.run("goal")
    workbench.call_tool("echo", {})
    run_id = workbench.log.all()[0].payload["run_id"]
    assert all(event.payload["run_id"] == run_id for event in workbench.log.all()[-2:])


def test_in_run_tool_events_are_correlated_before_provider_returns():
    workbench = None

    class ProviderWithTool:
        def implement(self, decision):
            if decision.action == "inspect":
                workbench.call_tool("echo", {})
                return {"facts": "seen"}
            return {"answer": "done"}

    workbench = SoftwareWorkbench(ProviderWithTool(), allowed_tools=("echo",))
    workbench.register_tool(ToolSpec("echo", "Echo", {
        "type": "object", "properties": {}, "required": []
    }, lambda _: "ok"))
    workbench.run("goal")
    run_id = workbench.log.all()[0].payload["run_id"]
    tool_events = [event for event in workbench.log.all() if event.kind.startswith("tool.")]
    assert tool_events and all(event.payload["run_id"] == run_id for event in tool_events)


def test_workbench_replays_committed_events_to_consumers():
    workbench = SoftwareWorkbench(Provider())
    workbench.run("goal")
    received = []
    workbench.bus.subscribe(received.append)
    assert workbench.replay_events() == len(workbench.log.all())
    assert received == list(workbench.log.all())


def test_workbench_connects_committed_events_to_cloud_events():
    received = []
    workbench = SoftwareWorkbench(Provider())
    publisher = workbench.connect_cloud_events(received.append, source="urn:test")
    workbench.run("goal")
    assert publisher.source == "urn:test"
    assert len(received) == len(workbench.log.all())
    assert received[0]["id"] == workbench.log.all()[0].event_id
    assert received[0]["source"] == "urn:test"


def test_workbench_normalizes_raw_prompt_before_execution():
    workbench = SoftwareWorkbench(Provider())
    state = workbench.run_prompt("Build an invoice workflow.")
    assert state.goal == "Build an invoice workflow."
    assert "PURPOSE: Build an invoice workflow." in state.facts["work_specification"]


def test_workbench_selects_context_by_priority_and_budget():
    from softwareworkbench.controls import ContextItem, TokenBudget

    workbench = SoftwareWorkbench(Provider(), token_budget=TokenBudget(3, 10))
    selected = workbench.run("goal", context_items=(
        ContextItem("low", "low priority", 0),
        ContextItem("high", "high", 10),
    ))
    assert selected.facts["context"] == [{"key": "high", "text": "high", "priority": 10}]


def test_workbench_exposes_configured_semantic_toolchain():
    from softwareworkbench.semantic import SemanticToolchain

    workbench = SoftwareWorkbench(
        Provider(), allowed_tools=("odrl.authorize",),
        semantic=SemanticToolchain(odrl=lambda request, policy: request == policy))
    assert workbench.authorize("request", "request") is True
    assert workbench.provenance("run", {"x": 1}).prov_o()
    assert workbench.semantic_tools() == SemanticToolchain.OPERATIONS
    assert workbench.call_semantic_tool("odrl.authorize", {
        "request": "request",
        "policy": "request",
    }) is True
    assert [event.kind for event in workbench.log.all()[-2:]] == ["tool.called", "tool.succeeded"]


def test_workbench_registers_named_pydantic_models():
    class Model:
        @classmethod
        def model_validate(cls, value):
            return {"validated": value["value"]}

    workbench = SoftwareWorkbench(Provider(), allowed_tools=("pydantic.validate",))
    assert workbench.register_pydantic_model("Invoice", Model) is workbench
    result = workbench.call_tool("pydantic.validate", {
        "model": "Invoice", "value": {"value": 7},
    })
    assert result.ok and result.output == {"validated": 7}


def test_workbench_registers_named_semantic_graphs():
    class Graph:
        def query(self, query):
            return [query]

    workbench = SoftwareWorkbench(Provider(), allowed_tools=("sparql.query",))
    assert workbench.register_semantic_graph("data", Graph()) is workbench
    result = workbench.call_tool("sparql.query", {
        "graph": "data", "query": "SELECT *",
    })
    assert result.ok and result.output == ["SELECT *"]


def test_provenance_tool_commits_prov_o_record():
    workbench = SoftwareWorkbench(Provider(), allowed_tools=("prov-o.provenance",))
    result = workbench.call_semantic_tool("prov-o.provenance", {
        "activity": "invoice.run", "payload": {"invoice": 1},
    })
    assert result.prov_o()
    event = workbench.log.all()[-1]
    assert event.payload["provenance"]["activity"] == "invoice.run"
    assert event.payload["provenance"]["prov_o"]


def test_semantic_rdf_results_are_serialized_for_registered_tools():
    from softwareworkbench.semantic import SemanticToolchain

    class Graph:
        def serialize(self, format="json"):
            return "<urn:result> <urn:ok> true ."

    semantic = SemanticToolchain(shacl=lambda data, **kwargs: (True, Graph(), "valid"))
    workbench = SoftwareWorkbench(Provider(), semantic=semantic,
                                  allowed_tools=("shacl.validate",))
    result = workbench.call_tool("shacl.validate", {
        "data_graph": Graph(), "shapes_graph": Graph(),
    })
    assert result.ok
    assert result.output[0] is True
    assert result.output[1] == "<urn:result> <urn:ok> true ."


def test_semantic_tool_failures_are_committed():
    workbench = SoftwareWorkbench(Provider())
    try:
        workbench.call_semantic_tool("unknown", {})
    except ValueError:
        pass
    assert [event.kind for event in workbench.log.all()] == ["tool.called", "tool.failed"]


def test_semantic_facade_validates_registered_tool_schema_before_execution():
    workbench = SoftwareWorkbench(Provider(), allowed_tools=("prov-o.provenance",))
    with pytest.raises(TypeError, match="activity"):
        workbench.call_semantic_tool("prov-o.provenance", {
            "activity": 42, "payload": {},
        })
    assert workbench.log.all()[-1].payload["error"] == "TypeError"


def test_semantic_tool_boundary_enforces_allow_list():
    workbench = SoftwareWorkbench(Provider())
    with pytest.raises(PermissionError):
        workbench.call_semantic_tool("odrl.authorize", {"request": {}, "policy": {}})
    assert workbench.log.all()[-1].payload["error"] == "PermissionError"


def test_workbench_proposes_learning_from_committed_history(tmp_path):
    class Optimizer:
        def compile(self, program, trainset):
            return {"program": program, "examples": len(trainset)}

    workbench = SoftwareWorkbench(Provider(), policy_version="rego-v9")
    workbench.run("goal")
    from softwareworkbench.learning import LearningProposalStore
    store = LearningProposalStore(tmp_path / "proposals.jsonl")
    proposal = workbench.propose_learning(Optimizer(), "program", lambda _: 0.9, store=store)
    assert proposal.source_policy == "rego-v9"
    assert proposal.dataset_version.startswith("dataset-v1-")
    assert proposal.evidence
    assert store.latest(proposal.proposal_id).status == "proposed"
    assert any(event.kind == "learning.proposed" for event in workbench.log.all())
    approved = workbench.approve_learning(store, proposal.proposal_id,
                                          minimum_metric=0.9, require_evidence=True)
    assert approved.status == "approved"
    assert any(event.kind == "learning.approved" for event in workbench.log.all())


def test_workbench_exports_versioned_learning_dataset(tmp_path):
    workbench = SoftwareWorkbench(Provider())
    workbench.run("goal")
    dataset = workbench.export_learning_dataset(str(tmp_path / "dataset.jsonl"))
    assert dataset.version.startswith("dataset-v1-")
    assert (tmp_path / "dataset.jsonl").exists()


def test_workbench_can_replay_and_inspect_an_explicit_run():
    workbench = SoftwareWorkbench(Provider())
    first = workbench.run("first")
    first_id = workbench.log.all()[0].payload["run_id"]
    workbench.run("second")
    assert workbench.replay(run_id=first_id).goal == first.goal
    assert workbench.inspect(run_id=first_id).goal == first.goal
