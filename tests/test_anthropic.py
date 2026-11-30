import json
import asyncio
import pytest

from softwareworkbench.controls import TokenBudget
from softwareworkbench.anthropic import AnthropicProvider, AsyncAnthropicProvider
from softwareworkbench.providers import TokenBudgetExceeded
from softwareworkbench.runtime import Decision


def test_anthropic_messages_adapter_uses_structured_deterministic_request():
    calls = []

    def transport(url, body, headers):
        calls.append((url, json.loads(body), headers))
        return json.dumps({"content": [{"type": "text", "text": '{"answer":"ok"}'}],
                           "usage": {"input_tokens": 5, "output_tokens": 2}}).encode()

    provider = AnthropicProvider("test-key", base_url="http://anthropic", transport=transport)
    result = provider.implement(
        Decision("implement", {"value": 1}, "facts"))
    assert result == {"answer": "ok"}
    assert provider.last_usage.as_dict() == {"input_tokens": 5, "output_tokens": 2, "estimated": False}
    assert calls[0][0].endswith("/v1/messages")
    assert calls[0][1]["temperature"] == 0
    assert calls[0][2]["anthropic-version"] == "2023-06-01"


def test_async_anthropic_provider_preserves_result():
    def transport(url, body, headers):
        return json.dumps({"content": [{"type": "text", "text": '{"answer":"ok"}'}]}).encode()

    provider = AsyncAnthropicProvider("test-key", base_url="http://anthropic", transport=transport)
    assert asyncio.run(provider.implement(Decision("implement", {}, "facts"))) == {"answer": "ok"}


def test_anthropic_adapter_accepts_base_url_with_v1_suffix():
    calls = []

    def transport(url, body, headers):
        calls.append(url)
        return json.dumps({"content": [{"type": "text", "text": '{"answer":"ok"}'}]}).encode()

    provider = AnthropicProvider("test-key", base_url="http://anthropic/v1", transport=transport)
    assert provider.implement(Decision("implement", {}, "facts")) == {"answer": "ok"}
    assert calls == ["http://anthropic/v1/messages"]


def test_anthropic_adapter_accepts_reasoning_and_fenced_json():
    def transport(url, body, headers):
        return json.dumps({"content": [{"type": "text", "text":
            "<think>Check.</think>\n```json\n{\"answer\":\"ok\"}\n```"}]}).encode()

    provider = AnthropicProvider("test-key", transport=transport)
    assert provider.implement(Decision("implement", {}, "facts")) == {"answer": "ok"}


def test_anthropic_adapter_enforces_input_budget_before_transport():
    called = []

    def transport(*args):
        called.append(True)
        return b"{}"

    provider = AnthropicProvider("test-key", budget=TokenBudget(1, 10), transport=transport)
    with pytest.raises(TokenBudgetExceeded, match="input"):
        provider.implement(Decision("implement", {"context": "x" * 100}, "facts"))
    assert not called


def test_async_anthropic_adapter_supports_async_transport():
    async def transport(url, body, headers):
        return json.dumps({"content": [{"type": "text", "text": '{"answer":"ok"}'}]}).encode()

    provider = AsyncAnthropicProvider("test-key", base_url="http://anthropic", transport=transport)
    assert asyncio.run(provider.implement(Decision("implement", {}, "facts"))) == {"answer": "ok"}


def test_async_anthropic_adapter_supports_async_callable_transport():
    class Transport:
        async def __call__(self, url, body, headers):
            return json.dumps({"content": [{"type": "text", "text": '{"answer":"ok"}'}]}).encode()

    provider = AsyncAnthropicProvider("test-key", base_url="http://anthropic", transport=Transport())
    assert asyncio.run(provider.implement(Decision("implement", {}, "facts"))) == {"answer": "ok"}
