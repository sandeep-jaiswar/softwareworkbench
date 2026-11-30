import pytest

from softwareworkbench.capabilities import available, require


def test_capabilities_are_explicit():
    state = available()
    assert set(("pydantic", "sparql", "shacl", "dspy", "langchain", "langgraph")) <= set(state)
    assert state["swrl"] and state["odrl"] and state["prov-o"]
    assert state["opa-rego"] and state["qwen3"] and state["openai"] and state["anthropic"]
    assert state["mcp"] and state["cloud-events"]


def test_missing_capability_reports_installable_name():
    with pytest.raises(RuntimeError):
        require("definitely-not-installed")
