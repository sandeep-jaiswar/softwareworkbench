import json

from softwareworkbench.anthropic import AnthropicProvider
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
