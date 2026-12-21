from softwareworkbench import EventLog, SoftwareWorkbench
import os


class Provider:
    def implement(self, decision):
        return {"ok": True}


def test_health_is_serializable_and_does_not_call_provider():
    workbench = SoftwareWorkbench(Provider(), log=EventLog())
    report = workbench.readiness()
    assert report.ready is True
    assert report.as_dict()["status"] == "ok"
    assert {item.name for item in report.checks} == {"policy", "provider", "event_log", "tools"}


def test_health_checks_existing_log_file_access_without_requiring_directory_write(tmp_path, monkeypatch):
    from softwareworkbench.storage import JsonlEventLog

    path = tmp_path / "events.jsonl"
    path.write_text("", encoding="utf-8")
    log = JsonlEventLog(path)
    original = os.access

    def access(candidate, mode):
        if os.fspath(candidate) == os.fspath(path):
            return True
        if mode == os.W_OK:
            return False
        return original(candidate, mode)

    monkeypatch.setattr("softwareworkbench.health.os.access", access)
    report = SoftwareWorkbench(object(), log=log).readiness()
    assert report.ready


def test_health_requires_parent_write_access_for_new_durable_log(tmp_path, monkeypatch):
    from softwareworkbench.storage import JsonlEventLog

    path = tmp_path / "new-events.jsonl"
    log = JsonlEventLog(path)
    monkeypatch.setattr("softwareworkbench.health.os.access", lambda *_: False)
    report = SoftwareWorkbench(object(), log=log).readiness()
    event_check = next(item for item in report.checks if item.name == "event_log")
    assert event_check.status == "error"
