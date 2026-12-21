from softwareworkbench import SoftwareWorkbench
from softwareworkbench.config import WorkbenchConfig


class Provider:
    def implement(self, decision):
        return {"answer": "done"}


def test_workbench_accepts_and_exposes_profiler_configuration():
    profiler = object()
    configuration = {"output": "profile.json", "sample_rate": 0.5}

    workbench = SoftwareWorkbench(
        Provider(), profiler=profiler, profiler_config=configuration
    )

    assert workbench.profiler is profiler
    assert workbench.profiler_config is configuration


def test_from_config_propagates_profiler_configuration():
    profiler = object()
    configuration = object()

    workbench = SoftwareWorkbench.from_config(
        Provider(), WorkbenchConfig(), profiler=profiler,
        profiler_config=configuration
    )

    assert workbench.profiler is profiler
    assert workbench.profiler_config is configuration


def test_profiler_arguments_work_with_composition_constructors():
    profiler = object()
    configuration = object()

    workbench = SoftwareWorkbench.from_langchain(
        Provider(), object(), profiler=profiler,
        profiler_config=configuration
    )

    assert workbench.profiler is profiler
    assert workbench.profiler_config is configuration
