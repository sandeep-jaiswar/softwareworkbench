import json
import asyncio
import pytest

from softwareworkbench.controls import TokenBudget
from softwareworkbench.openai import AsyncOpenAIProvider, OpenAIProvider
from softwareworkbench.providers import TokenBudgetExceeded
from softwareworkbench.runtime import Decision


def test_openai_adapter_uses_auth_and_structured_output():
    calls = []

    def transport(url, body, headers):
        calls.append((url, json.loads(body), headers))
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}],
                           "usage": {"prompt_tokens": 4, "completion_tokens": 1}}).encode()

    provider = OpenAIProvider("test-key", base_url="http://openai", transport=transport)
    result = provider.implement(
        Decision("implement", {}, "facts"))
    assert result == {"answer": "ok"}
    assert provider.last_usage.as_dict() == {"input_tokens": 4, "output_tokens": 1, "estimated": False}
    assert calls[0][2]["authorization"] == "Bearer test-key"
    assert calls[0][1]["temperature"] == 0


def test_async_openai_provider_preserves_result():
    def transport(url, body, headers):
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}]}).encode()

    provider = AsyncOpenAIProvider("test-key", base_url="http://openai", transport=transport)
    assert asyncio.run(provider.implement(Decision("implement", {}, "facts"))) == {"answer": "ok"}


def test_openai_adapter_accepts_reasoning_and_fenced_json():
    def transport(url, body, headers):
        return json.dumps({"choices": [{"message": {
            "content": "<think>Check.</think>\n```json\n{\"answer\":\"ok\"}\n```"
        }}]}).encode()

    provider = OpenAIProvider("test-key", transport=transport)
    assert provider.implement(Decision("implement", {}, "facts")) == {"answer": "ok"}


def test_openai_adapter_enforces_input_budget_before_transport():
    called = []

    def transport(*args):
        called.append(True)
        return b"{}"

    provider = OpenAIProvider("test-key", budget=TokenBudget(1, 10), transport=transport)
    with pytest.raises(TokenBudgetExceeded, match="input"):
        provider.implement(Decision("implement", {"context": "x" * 100}, "facts"))
    assert not called


def test_openai_adapter_enforces_reported_output_usage():
    def transport(url, body, headers):
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}],
                           "usage": {"prompt_tokens": 1, "completion_tokens": 20}}).encode()

    provider = OpenAIProvider("test-key", budget=TokenBudget(100, 2), transport=transport)
    with pytest.raises(TokenBudgetExceeded, match="provider-reported"):
        provider.implement(Decision("implement", {}, "facts"))


def test_async_openai_adapter_supports_async_transport():
    async def transport(url, body, headers):
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}]}).encode()

    provider = AsyncOpenAIProvider("test-key", base_url="http://openai", transport=transport)
    assert asyncio.run(provider.implement(Decision("implement", {}, "facts"))) == {"answer": "ok"}


def test_async_openai_adapter_supports_async_callable_transport():
    class Transport:
        async def __call__(self, url, body, headers):
            return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}]}).encode()

    provider = AsyncOpenAIProvider("test-key", base_url="http://openai", transport=Transport())
    assert asyncio.run(provider.implement(Decision("implement", {}, "facts"))) == {"answer": "ok"}
