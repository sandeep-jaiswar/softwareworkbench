from softwareworkbench.config import WorkbenchConfig
from softwareworkbench.runtime import EventLog
from softwareworkbench.storage import JsonlEventLog
from softwareworkbench.workbench import SoftwareWorkbench


class Provider:
    def implement(self, decision):
        return {"answer": "done"} if decision.action == "implement" else {"facts": "seen"}


def test_toml_config_loads_runtime_controls(tmp_path):
    path = tmp_path / "softwareworkbench.toml"
    event_log = tmp_path / "events.jsonl"
    path.write_text(f'[runtime]\nmodel = "Qwen/Qwen3-14B"\npolicy_version = "rego-v2"\nenforce_policy_version = true\nmax_attempts = 5\nevent_log = "{event_log.as_posix()}"\ntools = ["search", "echo"]\n[runtime.token_budget]\ninput = 200\noutput = 50\n', encoding="utf-8")
    config = WorkbenchConfig.from_toml(path)
    assert config.model == "Qwen/Qwen3-14B"
    assert config.tools == ("echo", "search")
    assert config.enforce_policy_version is True
    assert config.max_attempts == 5
    assert config.event_log == event_log.as_posix()
    assert config.token_budget.output_tokens == 50


def test_toml_config_rejects_ambiguous_runtime_types(tmp_path):
    path = tmp_path / "invalid.toml"
    path.write_text('[runtime]\nenforce_policy_version = "false"\n', encoding="utf-8")
    import pytest
    with pytest.raises(ValueError, match="boolean"):
        WorkbenchConfig.from_toml(path)


def test_toml_config_rejects_non_string_tools(tmp_path):
    path = tmp_path / "invalid.toml"
    path.write_text('[runtime]\ntools = "echo"\n', encoding="utf-8")
    import pytest
    with pytest.raises(ValueError, match="runtime.tools"):
        WorkbenchConfig.from_toml(path)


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


def test_configured_workbench_can_use_durable_event_log(tmp_path):
    path = tmp_path / "events.jsonl"
    config = WorkbenchConfig(event_log=str(path))
    workbench = SoftwareWorkbench.from_config(Provider(), config)
    workbench.run("goal")
    assert path.exists()
    assert len(workbench.log.all()) == len(JsonlEventLog(path).all())


def test_config_factory_preserves_fallback_and_safety_controls():
    from softwareworkbench.verification import ResultVerifier

    class Fallback:
        def implement(self, decision):
            return {"answer": "fallback"}

    config = WorkbenchConfig(tools=("echo",))
    verifier = ResultVerifier({"answer": str})
    workbench = SoftwareWorkbench.from_config(
        Provider(), config, fallback_providers=(Fallback(),),
        result_verifier=verifier,
        odrl_policies={"echo": {"permission": [{"tool": "echo", "arguments": {"allowed": True}}]}},
    )
    assert workbench.fallback_providers[0].__class__.__name__ == "Fallback"
    assert workbench.result_verifier is verifier
    assert workbench.tools.odrl_policies["echo"]


def test_relative_event_log_is_resolved_from_config_directory(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text('[runtime]\nevent_log = "var/events.jsonl"\n', encoding="utf-8")
    config = WorkbenchConfig.from_toml(config_path)
    assert config.event_log == str((tmp_path / "var" / "events.jsonl").resolve())


def test_relative_opa_policy_file_is_resolved_from_config_directory(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text('[policy]\nengine = "opa-cli"\nfile = "policies/default.rego"\n', encoding="utf-8")
    config = WorkbenchConfig.from_toml(config_path)
    assert config.opa_policy_file == str((tmp_path / "policies" / "default.rego").resolve())


def test_toml_config_loads_odrl_policies(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '[odrl.policies.echo]\npermission = [{tool = "echo", arguments = {allowed = true}}]\n',
        encoding="utf-8")
    config = WorkbenchConfig.from_toml(config_path)
    assert config.odrl_policies["echo"]["permission"][0]["arguments"]["allowed"] is True


def test_reference_configuration_declares_local_provider():
    from pathlib import Path

    config = WorkbenchConfig.from_toml(Path(__file__).parents[1] / "examples" / "softwareworkbench.toml")
    assert config.provider_kind == "qwen3"
    assert config.policy_engine == "fixture"
    assert config.event_log.endswith("var\\softwareworkbench-events.jsonl") or config.event_log.endswith(
        "var/softwareworkbench-events.jsonl")
    assert config.odrl_policies["search"]["permission"][0]["arguments"]["allowed"] is True


def test_toml_config_selects_opa_http_engine(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[policy]\nengine = "opa-http"\nendpoint = "http://opa"\npath = "sw/decision"\n', encoding="utf-8")
    config = WorkbenchConfig.from_toml(path)
    workbench = SoftwareWorkbench.from_config(Provider(), config)
    assert workbench.engine.__class__.__name__ == "OpaHttpDecisionEngine"


def test_toml_config_propagates_max_attempts_to_opa_engine():
    config = WorkbenchConfig(policy_engine="opa-http", opa_endpoint="http://opa", max_attempts=7)
    workbench = SoftwareWorkbench.from_config(Provider(), config)
    assert workbench.engine.max_attempts == 7


def test_toml_config_rejects_incomplete_opa_cli_config():
    config = WorkbenchConfig(policy_engine="opa-cli")
    try:
        SoftwareWorkbench.from_config(Provider(), config)
    except ValueError as error:
        assert "policy.file" in str(error)
    else:
        raise AssertionError("incomplete OPA CLI configuration was accepted")


def test_toml_config_constructs_qwen_provider_without_credentials(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[runtime]\nmodel = "Qwen/Qwen3-8B"\n[provider]\nkind = "qwen3"\nbase_url = "http://qwen"\n', encoding="utf-8")
    config = WorkbenchConfig.from_toml(path)
    workbench = SoftwareWorkbench.from_config(None, config)
    assert workbench.provider.__class__.__name__ == "Qwen3Provider"


def test_config_factory_constructs_vllm_and_sglang_aliases():
    for kind, expected in (("vllm", "VllmQwen3Provider"),
                           ("sglang", "SglangQwen3Provider"),
                           ("vllm-qwen3", "VllmQwen3Provider"),
                           ("sglang-qwen3", "SglangQwen3Provider")):
        config = WorkbenchConfig(provider_kind=kind, provider_base_url="http://local")
        workbench = SoftwareWorkbench.from_config(None, config)
        assert workbench.provider.__class__.__name__ == expected


def test_toml_config_requires_named_api_key_environment_variable(monkeypatch):
    config = WorkbenchConfig(provider_kind="openai", provider_api_key_env="SW_TEST_KEY")
    monkeypatch.delenv("SW_TEST_KEY", raising=False)
    try:
        SoftwareWorkbench.from_config(None, config)
    except ValueError as error:
        assert "SW_TEST_KEY" in str(error)
    else:
        raise AssertionError("missing provider credential was accepted")


def test_configured_opa_http_is_non_blocking_for_async_runs():
    import asyncio
    import json

    def transport(url, body):
        return json.dumps({"result": {
            "action": "implement", "arguments": {},
            "rationale": "OPA decision.", "policy_version": "rego-v1",
        }}).encode()

    config = WorkbenchConfig(policy_engine="opa-http", opa_endpoint="http://opa")
    workbench = SoftwareWorkbench.from_config(Provider(), config)
    workbench.engine.transport = transport
    state = asyncio.run(workbench.run_async("goal"))
    assert state.completed
