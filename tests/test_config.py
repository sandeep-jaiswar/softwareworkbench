from softwareworkbench.config import WorkbenchConfig
from softwareworkbench.runtime import EventLog
from softwareworkbench.workbench import SoftwareWorkbench


class Provider:
    def implement(self, decision):
        return {"answer": "done"} if decision.action == "implement" else {"facts": "seen"}


def test_toml_config_loads_runtime_controls(tmp_path):
    path = tmp_path / "softwareworkbench.toml"
    path.write_text('[runtime]\nmodel = "Qwen/Qwen3-14B"\npolicy_version = "rego-v2"\nenforce_policy_version = true\ntools = ["search", "echo"]\n[runtime.token_budget]\ninput = 200\noutput = 50\n', encoding="utf-8")
    config = WorkbenchConfig.from_toml(path)
    assert config.model == "Qwen/Qwen3-14B"
    assert config.tools == ("echo", "search")
    assert config.enforce_policy_version is True
    assert config.token_budget.output_tokens == 50


def test_configured_workbench_emits_configured_manifest():
    config = WorkbenchConfig(model="model", policy_version="rego-v2", input_tokens=10, output_tokens=5, tools=("echo",))
    workbench = SoftwareWorkbench.from_config(Provider(), config, log=EventLog())
    workbench.run("goal")
    manifest = workbench.log.all()[0].payload["manifest"]
    assert manifest["model"] == "model"
    assert manifest["tools"] == ["echo"]


def test_configured_workbench_applies_strict_policy_gate():
    config = WorkbenchConfig(model="model", policy_version="rego-v2", enforce_policy_version=True)
    workbench = SoftwareWorkbench.from_config(Provider(), config)
    assert workbench.run("goal").completed
