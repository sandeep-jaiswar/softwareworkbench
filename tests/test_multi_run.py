from softwareworkbench.events import ExecutionReplayer
from softwareworkbench.inspection import RunInspector
from softwareworkbench.runtime import AgentRuntime, EventLog


class Provider:
    def implement(self, decision):
        return {"facts": "seen"} if decision.action == "inspect" else {"answer": "done"}


def test_shared_log_keeps_runs_separate():
    log = EventLog()
    runtime = AgentRuntime(Provider(), log=log)
    runtime.run("first")
    runtime.run("second")
    report = RunInspector().inspect(log.all())
    recovered = ExecutionReplayer().replay(log.all())
    assert report.goal == "second"
    assert recovered.goal == "second"
    assert len({event.payload["run_id"] for event in log.all()}) == 2
