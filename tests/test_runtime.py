from softwareworkbench.runtime import AgentRuntime, Decision, Event
from softwareworkbench.storage import JsonlEventLog
from softwareworkbench.adapters import RunnableProvider
from softwareworkbench.controls import ToolPolicy
from softwareworkbench.tools import ToolRegistry, ToolSpec


class Provider:
    def implement(self, decision):
        if decision.action == "inspect":
            return {"facts": "observed"}
        return {"answer": "done"}


class BrokenProvider:
    def implement(self, decision):
        raise RuntimeError("provider unavailable")


def test_runtime_is_replayable_and_execution_ids_are_unique():
    first_runtime = AgentRuntime(Provider())
    second_runtime = AgentRuntime(Provider())
    assert first_runtime.run("answer the question").completed
    assert second_runtime.run("answer the question").completed
    first_id = first_runtime.log.all()[0].payload["run_id"]
    second_id = second_runtime.log.all()[0].payload["run_id"]
    assert first_id != second_id
    assert first_runtime.log.all()[0].payload["manifest"]["run_fingerprint"] == \
        second_runtime.log.all()[0].payload["manifest"]["run_fingerprint"]


def test_decision_is_explicit_and_versioned():
    runtime = AgentRuntime(Provider())
    runtime.run("goal")
    decision = runtime.log.all()[1].payload["decision"]
    assert decision["policy_version"] == "rego-fixture-v1"
    assert decision["action"] == "inspect"


def test_provider_failure_is_bounded_and_recorded_as_repair():
    runtime = AgentRuntime(BrokenProvider())
    state = runtime.run("goal")
    kinds = [event.kind for event in runtime.log.all()]
    assert not state.completed
    assert state.attempts == 3
    assert kinds.count("effect.failed") == 3
    assert kinds.count("run.repair_requested") == 3
    assert runtime.log.all()[-2].payload["action"] == "stop"
    assert all(event.payload["action"] != "switch_provider"
               for event in runtime.log.all() if event.kind == "run.repair_requested")
    failure = next(event for event in runtime.log.all() if event.kind == "effect.failed")
    assert failure.payload["error_code"] == "runtimeerror_failure"
    assert failure.payload["retryable"] is True


def test_permission_failures_stop_without_repeating_the_same_effect():
    class ForbiddenProvider:
        def implement(self, decision):
            raise PermissionError("denied")

    runtime = AgentRuntime(ForbiddenProvider())
    state = runtime.run("goal")
    assert not state.completed
    assert [event.kind for event in runtime.log.all()].count("effect.failed") == 1
    repair = next(event for event in runtime.log.all() if event.kind == "run.repair_requested")
    assert repair.payload["action"] == "stop"


def test_tool_timeout_remains_retryable_but_tool_permission_denial_stops():
    calls = []
    tools = ToolRegistry(ToolPolicy(["probe"]))

    def probe(_):
        calls.append(True)
        if len(calls) == 1:
            raise TimeoutError()
        return {"answer": "ok"}

    tools.register(ToolSpec("probe", "Probe", {
        "type": "object", "properties": {}, "required": []
    }, probe))

    class Engine:
        def decide(self, state):
            if "output" not in state.facts:
                return Decision("tool", {"name": "probe", "arguments": {}}, "Probe.", "rego-v1")
            return Decision("finish", {}, "Done.", "rego-v1")

    runtime = AgentRuntime(lambda _: {}, engine=Engine(), tool_executor=tools.call_tool)
    assert runtime.run("goal").completed
    failures = [event for event in runtime.log.all() if event.kind == "effect.failed"]
    assert failures[0].payload["error_code"] == "timeouterror_transient"
    assert failures[0].payload["retryable"] is True

    denied = AgentRuntime(lambda _: {}, engine=Engine(), tool_executor=ToolRegistry(
        ToolPolicy([])).call_tool)
    state = denied.run("goal")
    assert not state.completed
    assert [event for event in denied.log.all() if event.kind == "effect.failed"][0].payload["error_code"] == "permission_denied"


def test_reduce_context_repair_changes_next_attempt_input():
    seen = []

    class BrokenOnce:
        def implement(self, decision):
            seen.append(decision.arguments.get("facts", {}).get("context"))
            if len(seen) == 1:
                raise ValueError("context too large")
            return {"answer": "done"}

    runtime = AgentRuntime(BrokenOnce())
    state = runtime.run("goal", initial_facts={"context": [1, 2, 3, 4]})
    assert state.completed
    assert seen == [[1, 2, 3, 4], [1, 2]]


def test_switch_provider_repair_rotates_to_declared_fallback():
    class Primary:
        def implement(self, decision):
            raise RuntimeError("primary unavailable")

    class Fallback:
        def implement(self, decision):
            return {"facts": "observed"} if decision.action == "inspect" else {"answer": "done"}

    runtime = AgentRuntime(Primary(), fallback_providers=(Fallback(),))
    state = runtime.run("goal")
    assert state.completed
    assert any(event.payload.get("action") == "switch_provider" for event in runtime.log.all())
    assert [event.payload["provider"] for event in runtime.log.all()
            if event.kind == "effect.failed"] == ["Primary"]
    assert [event.payload["provider"] for event in runtime.log.all()
            if event.kind == "effect.succeeded"] == ["Fallback", "Fallback"]


def test_jsonl_log_reloads_and_verifies_integrity(tmp_path):
    path = tmp_path / "events.jsonl"
    log = JsonlEventLog(path)
    runtime = AgentRuntime(Provider(), log=log)
    runtime.run("goal")
    restored = JsonlEventLog(path)
    assert restored.all() == log.all()


def test_invalid_decision_is_rejected_before_provider_call():
    class BadDecision:
        def __call__(self, state):
            return Decision("unknown", {}, "bad")

    runtime = AgentRuntime(Provider(), decide=BadDecision())
    try:
        runtime.run("goal")
    except ValueError as error:
        assert "unsupported action" in str(error)
    else:
        raise AssertionError("invalid decision was accepted")
    assert [event.kind for event in runtime.log.all()] == [
        "run.started", "decision.rejected", "run.completed"
    ]
    assert runtime.log.all()[1].payload["error_code"] == "valueerror_validation"


def test_decision_engine_failure_is_recorded_and_bounded():
    class BrokenEngine:
        def decide(self, state):
            raise ConnectionError("OPA unavailable")

    runtime = AgentRuntime(Provider(), engine=BrokenEngine())
    state = runtime.run("goal")
    assert not state.completed
    assert [event.kind for event in runtime.log.all()].count("decision.failed") == 3
    assert runtime.log.all()[-2].payload["action"] == "stop"


def test_decision_failure_applies_context_repair_before_retry():
    seen = []

    class Engine:
        def decide(self, state):
            seen.append(state.facts["context"])
            if len(seen) == 1:
                raise ValueError("context too large")
            return Decision("finish", {}, "Done.", "rego-v1")

    state = AgentRuntime(Provider(), engine=Engine()).run("goal", initial_facts={"context": [1, 2, 3, 4]})
    assert state.completed
    assert seen == [[1, 2, 3, 4], [1, 2]]


def test_unknown_policy_repair_stops_safely():
    class Engine:
        def decide(self, state):
            return Decision("repair", {"action": "unknown"}, "Repair.", "rego-v1")

    runtime = AgentRuntime(Provider(), engine=Engine())
    state = runtime.run("goal")
    assert not state.completed
    assert runtime.log.all()[-2].payload["action"] == "stop"


def test_jsonl_log_rejects_tampering(tmp_path):
    path = tmp_path / "events.jsonl"
    log = JsonlEventLog(path)
    log.append(Event("input", {"value": 1}))
    path.write_text(path.read_text().replace('"value":1', '"value":2'), encoding="utf-8")
    try:
        JsonlEventLog(path)
    except ValueError as error:
        assert "integrity" in str(error)
    else:
        raise AssertionError("tampered log was accepted")


def test_runnable_adapter_normalizes_scalar_output():
    class Runnable:
        def invoke(self, value):
            assert value["action"] == "inspect"
            return "observed"

    result = RunnableProvider(Runnable()).implement(Decision("inspect", {}, "inspect"))
    assert result == {"result": "observed"}


def test_runtime_tool_decision_uses_registered_executor_before_provider():
    calls = []

    def execute(name, arguments):
        calls.append((name, arguments))
        return type("ToolResult", (), {"ok": True, "output": {"value": 3}})()

    class Engine:
        def decide(self, state):
            if "output" not in state.facts:
                return Decision("tool", {"name": "echo", "arguments": {"x": 1}}, "Use the tool.", "rego-v1")
            return Decision("finish", {}, "The tool completed.", "rego-v1")

    runtime = AgentRuntime(lambda _: {"unexpected": True}, engine=Engine(),
                           tool_executor=execute)
    state = runtime.run("goal")
    assert state.completed and state.facts == {"tool": "echo", "output": {"value": 3}}
    assert calls == [("echo", {"x": 1})]
    assert runtime.log.all()[2].payload["provider"] == "tool-registry"


def test_runtime_decision_state_contains_explicit_controls():
    from softwareworkbench.controls import TokenBudget
    seen = []

    class Engine:
        def decide(self, state):
            seen.append((state.token_budget, state.tools))
            return Decision("finish", {}, "Done.", "rego-v1")

    AgentRuntime(Provider(), engine=Engine(), token_budget=TokenBudget(12, 5),
                 tools=("search", "echo")).run("goal")
    assert seen == [(TokenBudget(12, 5), ("echo", "search"))]


def test_runtime_decision_state_contains_policy_version():
    seen = []

    class Engine:
        def decide(self, state):
            seen.append(state.policy_version)
            return Decision("finish", {}, "Done.", "rego-v9")

    AgentRuntime(Provider(), engine=Engine(), policy_version="rego-v9").run("goal")
    assert seen == ["rego-v9"]


def test_runtime_decision_state_contains_max_attempts():
    seen = []

    class Engine:
        def decide(self, state):
            seen.append(state.max_attempts)
            return Decision("finish", {}, "Done.", "rego-v1")

    from softwareworkbench.healing import SelfHealer
    AgentRuntime(Provider(), engine=Engine(), healer=SelfHealer(7)).run("goal")
    assert seen == [7]


def test_decision_event_records_complete_policy_input():
    from softwareworkbench.controls import TokenBudget

    class Engine:
        def decide(self, state):
            return Decision("finish", {}, "Done.", "rego-v1")

    runtime = AgentRuntime(Provider(), engine=Engine(), token_budget=TokenBudget(12, 5),
                           tools=("search",))
    runtime.run("goal")
    recorded = runtime.log.all()[1].payload["state"]
    assert recorded["token_budget"] == {"input": 12, "output": 5}
    assert recorded["tools"] == ["search"]
    assert recorded["policy_version"] == "rego-v1"


def test_decision_input_projection_does_not_expose_live_facts():
    class Engine:
        def decide(self, state):
            from softwareworkbench.runtime import state_input
            projected = state_input(state)
            projected["facts"]["mutated"] = True
            return Decision("finish", {}, "Done.", "rego-v1")

    state = AgentRuntime(Provider(), engine=Engine()).run("goal", initial_facts={"safe": True})
    assert state.facts == {"safe": True}


def test_runtime_reports_profile_phases_without_changing_events():
    class Profiler:
        def __init__(self):
            self.samples = []
            self.reported = None

        def record(self, phase, duration_ms, **kwargs):
            self.samples.append((phase, duration_ms, kwargs))

        def report(self, run_id, results):
            self.reported = (run_id, results)

    profiler = Profiler()
    runtime = AgentRuntime(Provider(), profiler=profiler)
    runtime.run("goal")

    phases = {sample[0] for sample in profiler.samples}
    assert {"decision", "provider_effect", "event_append", "total_run"} <= phases
    assert profiler.reported[0] == runtime.log.all()[0].payload["run_id"]
    assert runtime.profile_results == profiler.reported[1]
    assert all(event.event_id for event in runtime.log.all())


def test_runtime_does_not_call_profiler_when_disabled():
    class DisabledProfiler:
        enabled = False

        def record(self, *args, **kwargs):
            raise AssertionError("disabled profiler was used")

    runtime = AgentRuntime(Provider(), profiler=DisabledProfiler())
    runtime.run("goal")
    assert runtime.profile_results == {}

