from softwareworkbench.inspection import RunInspector
from softwareworkbench.runtime import AgentRuntime, Decision, EventLog
from softwareworkbench.healing import SelfHealer
from softwareworkbench.usage import UsageTrackingProvider


class Provider:
    def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


def test_run_inspector_derives_awareness_from_events():
    runtime = AgentRuntime(UsageTrackingProvider(Provider()), log=EventLog(), model_name="Qwen3", policy_version="rego-v4")
    runtime.run("goal")
    report = RunInspector().inspect(runtime.log.all())
    assert report.goal == "goal"
    assert report.model == "Qwen3"
    assert report.policy_version == "rego-v4"
    assert report.decisions == ("inspect", "implement")
    assert report.decision_traces[0].rationale == "Facts are required."
    assert report.decision_traces[0].policy_version == "rego-fixture-v1"
    assert report.effects_succeeded == 2
    assert report.facts == {"facts": "seen", "answer": "done"}
    assert report.completed is True
    assert report.input_tokens > 0
    assert report.output_tokens > 0
    assert report.usage_estimated is True


def test_run_inspector_counts_decision_failures():
    class Engine:
        def decide(self, state):
            raise ConnectionError("OPA unavailable")

    runtime = AgentRuntime(Provider(), engine=Engine())
    runtime.run("goal")
    assert RunInspector().inspect(runtime.log.all()).decision_failures == 3


def test_run_inspector_counts_rejected_decisions():
    from softwareworkbench.runtime import Decision

    runtime = AgentRuntime(Provider(), decide=lambda _: Decision("invalid", {}, "bad"))
    try:
        runtime.run("goal")
    except ValueError:
        pass
    assert RunInspector().inspect(runtime.log.all()).decision_rejections == 1


def test_run_inspector_reports_provider_path():
    class Primary:
        def implement(self, decision):
            raise RuntimeError("unavailable")

    class Fallback:
        def implement(self, decision):
            return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}

    runtime = AgentRuntime(Primary(), fallback_providers=(Fallback(),))
    runtime.run("goal")
    assert RunInspector().inspect(runtime.log.all()).providers == ("Primary", "Fallback")


def test_run_inspector_reports_max_attempts():
    runtime = AgentRuntime(Provider(), healer=SelfHealer(2))
    runtime.run("goal")
    assert RunInspector().inspect(runtime.log.all()).max_attempts == 2


def test_run_inspector_rejects_tampered_events():
    runtime = AgentRuntime(Provider())
    runtime.run("goal")
    events = list(runtime.log.all())
    events[0] = type(events[0])(events[0].kind, {"goal": "tampered"}, events[0].sequence, events[0].event_id)
    try:
        RunInspector().inspect(events)
    except ValueError as error:
        assert "integrity" in str(error)
    else:
        raise AssertionError("tampered events were inspected")
