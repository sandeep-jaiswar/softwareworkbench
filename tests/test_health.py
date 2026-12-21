from softwareworkbench import EventLog, SoftwareWorkbench


class Provider:
    def implement(self, decision):
        return {"ok": True}


def test_health_is_serializable_and_does_not_call_provider():
    workbench = SoftwareWorkbench(Provider(), log=EventLog())
    report = workbench.readiness()
    assert report.ready is True
    assert report.as_dict()["status"] == "ok"
    assert {item.name for item in report.checks} == {"policy", "provider", "event_log", "tools"}
