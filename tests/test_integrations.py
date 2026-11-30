import json
import asyncio
import pytest

from softwareworkbench.learning import DspyOfflineLearner
from softwareworkbench.qwen import (AsyncSglangQwen3Provider, AsyncVllmQwen3Provider,
                                    OpenAICompatibleProvider, SglangQwen3Provider,
                                    Qwen3Provider, VllmQwen3Provider)
from softwareworkbench.rego import AsyncOpaHttpDecisionEngine, OpaHttpDecisionEngine
from softwareworkbench.runtime import Decision, ExecutionState
from softwareworkbench.controls import TokenBudget
from softwareworkbench.providers import TokenBudgetExceeded


def test_opa_engine_sends_explicit_input_and_reads_decision():
    calls = []

    def transport(url, body):
        calls.append((url, json.loads(body)))
        return json.dumps({"result": {"action": "inspect", "arguments": {"goal": "x"},
                                      "rationale": "Facts are required.", "policy_version": "rego-v1"}}).encode()

    engine = OpaHttpDecisionEngine("http://opa:8181", "softwareworkbench/decision", transport=transport)
    decision = engine.decide(ExecutionState("x"))
    assert decision.action == "inspect"
    assert calls[0][0].endswith("/v1/data/softwareworkbench/decision")
    assert calls[0][1]["input"]["goal"] == "x"
    assert calls[0][1]["input"]["max_attempts"] == 3
    assert calls[0][1]["input"]["token_budget"] == {"input": 4096, "output": 1024}
    assert calls[0][1]["input"]["tools"] == []
    assert calls[0][1]["input"]["policy_version"] == "rego-v1"


def test_async_opa_http_engine_preserves_decision_contract():
    def transport(url, body):
        return json.dumps({"result": {"action": "finish", "arguments": {},
                                      "rationale": "Done.", "policy_version": "rego-v1"}}).encode()

    async def run():
        return await AsyncOpaHttpDecisionEngine("http://opa:8181", "softwareworkbench/decision",
                                                transport=transport).decide(ExecutionState("x"))

    assert asyncio.run(run()).action == "finish"


def test_async_opa_http_engine_supports_async_transport():
    async def transport(url, body):
        return json.dumps({"result": {"action": "finish", "arguments": {},
                                      "rationale": "Done.", "policy_version": "rego-v1"}}).encode()

    async def run():
        engine = AsyncOpaHttpDecisionEngine("http://opa:8181", "softwareworkbench/decision",
                                            transport=transport)
        return await engine.decide(ExecutionState("x"))

    assert asyncio.run(run()).action == "finish"


def test_async_opa_http_engine_supports_async_callable_transport():
    class Transport:
        async def __call__(self, url, body):
            return json.dumps({"result": {"action": "finish", "arguments": {},
                                          "rationale": "Done.", "policy_version": "rego-v1"}}).encode()

    async def run():
        engine = AsyncOpaHttpDecisionEngine("http://opa:8181", "softwareworkbench/decision",
                                            transport=Transport())
        return await engine.decide(ExecutionState("x"))

    assert asyncio.run(run()).action == "finish"


def test_qwen_adapters_use_openai_compatible_contract():
    def transport(url, body):
        request = json.loads(body)
        assert url.endswith("/v1/chat/completions")
        assert request["temperature"] == 0
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}],
                           "usage": {"prompt_tokens": 3, "completion_tokens": 2}}).encode()

    decision = Decision("implement", {"x": 1}, "facts")
    vllm = VllmQwen3Provider("http://vllm", transport=transport)
    assert vllm.implement(decision) == {"answer": "ok"}
    assert vllm.last_usage.as_dict() == {"input_tokens": 3, "output_tokens": 2, "estimated": False}
    assert SglangQwen3Provider("http://sglang", transport=transport).implement(decision) == {"answer": "ok"}


def test_qwen_adapter_accepts_reasoning_block_before_structured_json():
    def transport(url, body):
        return json.dumps({"choices": [{"message": {
            "content": "<think>Check the facts.</think>\n```json\n{\"answer\":\"ok\"}\n```"
        }}]}).encode()

    result = Qwen3Provider("http://qwen", transport=transport).implement(
        Decision("implement", {}, "facts"))
    assert result == {"answer": "ok"}


def test_generic_openai_compatible_provider_supports_other_models():
    def transport(url, body):
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}]}).encode()

    result = OpenAICompatibleProvider("http://provider", "other-model", transport=transport).implement(
        Decision("implement", {}, "facts"))
    assert result == {"answer": "ok"}


def test_openai_compatible_adapters_accept_base_url_with_v1_suffix():
    calls = []

    def transport(url, body):
        calls.append(url)
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}]}).encode()

    decision = Decision("implement", {}, "facts")
    assert VllmQwen3Provider("http://vllm/v1", transport=transport).implement(decision) == {"answer": "ok"}
    assert OpenAICompatibleProvider("http://provider/v1", "other-model", transport=transport).implement(decision) == {
        "answer": "ok"
    }
    assert calls == ["http://vllm/v1/chat/completions", "http://provider/v1/chat/completions"]


def test_async_qwen_adapters_support_async_transport():
    async def transport(url, body):
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}]}).encode()

    async def run():
        decision = Decision("implement", {}, "facts")
        vllm = AsyncVllmQwen3Provider("http://vllm", transport=transport)
        sglang = AsyncSglangQwen3Provider("http://sglang", transport=transport)
        return await vllm.implement(decision), await sglang.implement(decision)

    assert asyncio.run(run()) == ({"answer": "ok"}, {"answer": "ok"})


def test_qwen_adapter_enforces_input_budget_before_transport():
    called = []

    def transport(*args):
        called.append(True)
        return b"{}"

    provider = VllmQwen3Provider("http://vllm", budget=TokenBudget(1, 10), transport=transport)
    with pytest.raises(TokenBudgetExceeded, match="input"):
        provider.implement(Decision("implement", {"context": "x" * 100}, "facts"))
    assert not called


def test_dspy_learning_creates_a_proposal_without_deployment():
    class Optimizer:
        def compile(self, program, trainset):
            return {"program": program, "examples": len(trainset)}

    learner = DspyOfflineLearner(Optimizer(), evaluator=lambda candidate: 0.91)
    proposal = learner.propose("program", ["a", "b"], source_policy="rego-v1")
    assert proposal.status == "proposed"
    assert proposal.source_policy == "rego-v1"
    assert proposal.metric == 0.91
    assert len(proposal.proposal_id) == 64
