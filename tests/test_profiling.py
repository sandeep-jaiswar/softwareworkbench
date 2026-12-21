import json
import time

from softwareworkbench.profiling import ProfileReport, Profiler


def test_disabled_profiler_is_a_noop():
    profiler = Profiler()
    with profiler.run("ignored") as run:
        assert run is None
        with profiler.phase("phase"):
            pass
    assert profiler.report().as_dict()["run_count"] == 0


def test_profiler_records_phases_and_aggregates_runs():
    profiler = Profiler(enabled=True)
    with profiler.run("first"):
        with profiler.phase("policy", metadata={"provider": "opa"}):
            time.sleep(0.001)
    with profiler.run("second"):
        with profiler.phase("policy"):
            pass

    report = profiler.report()
    assert len(report.runs) == 2
    assert report.runs[0].run_id == "first"
    assert report.runs[0].phases[0].metadata == {"provider": "opa"}
    summary = report.phase_summaries[0]
    assert summary.name == "policy"
    assert summary.count == 2
    assert summary.total_ms >= summary.max_ms >= summary.min_ms >= 0


def test_failed_phase_is_recorded_and_exception_propagates():
    profiler = Profiler(enabled=True)
    try:
        with profiler.run("failure"):
            with profiler.phase("provider"):
                raise RuntimeError("boom")
    except RuntimeError:
        pass

    phase = profiler.report().runs[0].phases[0]
    assert phase.failed is True
    assert profiler.report().phase_summaries[0].failures == 1


def test_report_serializes_to_json_and_json_file(tmp_path):
    profiler = Profiler(enabled=True)
    with profiler.run("json"):
        with profiler.phase("serialize"):
            pass

    report = profiler.report()
    decoded = json.loads(report.to_json())
    assert decoded["run_count"] == 1
    assert decoded["phases"][0]["name"] == "serialize"
    path = tmp_path / "profile.json"
    report.write_json(path)
    assert json.loads(path.read_text(encoding="utf-8")) == decoded
