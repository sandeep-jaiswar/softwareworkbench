import pytest

from softwareworkbench.controls import ContextItem, ContextSelector, RunManifest, TokenBudget, ToolPolicy, estimate_tokens
from softwareworkbench.runtime import AgentRuntime


def test_context_selection_is_priority_ordered_and_budgeted():
    items = [ContextItem("low", "x" * 100, 1), ContextItem("high", "y", 10), ContextItem("tie", "z", 1)]
    selected = ContextSelector().select(items, TokenBudget(1, 1))
    assert [item.key for item in selected] == ["high"]
    assert estimate_tokens("abcd") == 1


def test_context_selection_is_stable_for_duplicate_keys():
    selector = ContextSelector()
    budget = TokenBudget(2, 1)
    first = selector.select((ContextItem("same", "z", 1), ContextItem("same", "a", 1)), budget)
    second = selector.select((ContextItem("same", "a", 1), ContextItem("same", "z", 1)), budget)
    assert first == second


def test_tool_policy_rejects_undeclared_tools():
    policy = ToolPolicy(["search"])
    policy.authorize("search")
    with pytest.raises(PermissionError):
        policy.authorize("shell")


def test_run_manifest_is_deterministic_and_declares_controls():
    first = RunManifest.create("goal", policy_version="rego-v1", model="Qwen3", budget=TokenBudget(10, 5), tools=["b", "a"])
    second = RunManifest.create("goal", policy_version="rego-v1", model="Qwen3", budget=TokenBudget(10, 5), tools=["a", "b"])
    assert first.run_fingerprint == second.run_fingerprint
    assert first.run_id != second.run_id
    assert first.tools == ("a", "b")
    changed = RunManifest.create("goal", policy_version="rego-v1", model="Qwen3",
                                 budget=TokenBudget(10, 5), tools=["a", "b"],
                                 inputs={"different": True})
    assert first.run_id != changed.run_id
    assert first.run_fingerprint != changed.run_fingerprint


def test_manifest_identity_includes_max_attempts():
    first = RunManifest.create("goal", policy_version="rego-v1", model="Qwen3",
                               budget=TokenBudget(10, 5), max_attempts=2)
    second = RunManifest.create("goal", policy_version="rego-v1", model="Qwen3",
                                budget=TokenBudget(10, 5), max_attempts=3)
    assert first.run_fingerprint != second.run_fingerprint


def test_runtime_manifest_uses_declared_deployment_controls():
    class Provider:
        def implement(self, decision):
            return {"answer": "done"} if decision.action == "implement" else {"facts": "seen"}

    runtime = AgentRuntime(Provider(), model_name="Qwen3", policy_version="rego-v2",
                           token_budget=TokenBudget(100, 20), tools=("search",))
    runtime.run("goal")
    manifest = runtime.log.all()[0].payload["manifest"]
    assert manifest["model"] == "Qwen3"
    assert manifest["policy_version"] == "rego-v2"
    assert manifest["budget"] == {"input_tokens": 100, "output_tokens": 20}
    assert manifest["tools"] == ["search"]
