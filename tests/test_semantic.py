import pytest

from softwareworkbench.semantic import SemanticToolchain


def test_pydantic_boundary_supports_model_validate_shape():
    class Model:
        @classmethod
        def model_validate(cls, value):
            return {"validated": value["value"]}

    assert SemanticToolchain.pydantic(Model, {"value": 3}) == {"validated": 3}


def test_sparql_boundary_uses_graph_query():
    class Graph:
        def query(self, query):
            return [query]

    assert SemanticToolchain.sparql(Graph(), "SELECT *") == ["SELECT *"]


def test_shacl_swrl_odrl_are_bound_and_deterministic():
    toolchain = SemanticToolchain(shacl=lambda data, **kwargs: (True, data, kwargs),
                                  swrl=lambda graph, rules: (graph, rules),
                                  odrl=lambda request, policy: request == policy)
    assert toolchain.shacl_validate("data", "shapes")[0] is True
    assert toolchain.swrl_infer("graph", "rules") == ("graph", "rules")
    assert toolchain.odrl_authorize("request", "request") is True
    assert toolchain.provenance("run", {"value": 1}).prov_o()[2][1] == "prov:wasGeneratedBy"


def test_builtin_swrl_and_odrl_subsets_work_without_optional_engines():
    toolchain = SemanticToolchain()
    assert toolchain.swrl_infer({"role": "admin"}, [{"if": {"role": "admin"}, "then": {"can_read": True}}]) == {
        "role": "admin", "can_read": True}
    assert toolchain.odrl_authorize({"action": "read", "subject": "agent"}, {
        "permission": [{"action": "read", "subject": "agent"}]}) is True
    assert toolchain.odrl_authorize({"action": "read", "subject": "agent"}, {
        "permission": [{"action": "read", "subject": "agent"}],
        "prohibition": [{"action": "read", "subject": "agent"}]}) is False


def test_builtin_semantic_rules_reject_malformed_unbounded_inputs():
    with pytest.raises(ValueError, match="max_rounds"):
        SemanticToolchain().swrl_infer({}, [], max_rounds=0)
    with pytest.raises(TypeError, match="ODRL permission"):
        SemanticToolchain().odrl_authorize({}, {"permission": {}})


def test_registered_graph_names_are_resolved_for_swrl_calls():
    toolchain = SemanticToolchain(graphs={"facts": {"role": "admin"}})
    assert toolchain.call("swrl.infer", {
        "graph": "facts",
        "rules": [{"if": {"role": "admin"}, "then": {"can_read": True}}],
    }) == {"role": "admin", "can_read": True}


def test_serialized_swrl_calls_can_set_a_positive_round_bound():
    toolchain = SemanticToolchain(graphs={"facts": {"role": "admin"}})
    with pytest.raises(ValueError, match="max_rounds"):
        toolchain.call("swrl.infer", {
            "graph": "facts", "rules": [], "max_rounds": 0,
        })


def test_invalid_odrl_result_is_explicit():
    with pytest.raises(TypeError, match="bool"):
        SemanticToolchain(odrl=lambda request, policy: "maybe").odrl_authorize({}, {})


def test_semantic_operations_are_stable_and_dispatchable():
    toolchain = SemanticToolchain()
    assert toolchain.operations() == (
        "pydantic.validate", "shacl.validate", "sparql.query",
        "swrl.infer", "odrl.authorize", "prov-o.provenance",
    )
    assert toolchain.call("odrl.authorize", {
        "request": {"action": "read"},
        "policy": {"permission": [{"action": "read"}]},
    }) is True
    with pytest.raises(ValueError, match="unknown semantic operation"):
        toolchain.call("unknown", {})


def test_pydantic_models_can_use_stable_names_for_serialized_tools():
    class Model:
        @classmethod
        def model_validate(cls, value):
            return {"validated": value["value"]}

    toolchain = SemanticToolchain(models={"Invoice": Model})
    assert toolchain.call("pydantic.validate", {
        "model": "Invoice", "value": {"value": 7},
    }) == {"validated": 7}


def test_rdf_graphs_can_use_stable_names_for_serialized_tools():
    class Graph:
        def query(self, query):
            return [query]

    toolchain = SemanticToolchain(graphs={"data": Graph()})
    assert toolchain.call("sparql.query", {
        "graph": "data", "query": "SELECT *",
    }) == ["SELECT *"]
