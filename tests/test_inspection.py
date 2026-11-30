from softwareworkbench.inspection import RunInspector
from softwareworkbench.runtime import AgentRuntime, EventLog


class Provider:
    def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


def test_run_inspector_derives_awareness_from_events():
    runtime = AgentRuntime(Provider(), log=EventLog(), model_name="Qwen3", policy_version="rego-v4")
    runtime.run("goal")
    report = RunInspector().inspect(runtime.log.all())
    assert report.goal == "goal"
    assert report.model == "Qwen3"
    assert report.policy_version == "rego-v4"
    assert report.decisions == ("inspect", "implement")
    assert report.effects_succeeded == 2
    assert report.completed is True
