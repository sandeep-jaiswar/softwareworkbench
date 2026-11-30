import json
import asyncio

from softwareworkbench.openai import AsyncOpenAIProvider, OpenAIProvider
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
