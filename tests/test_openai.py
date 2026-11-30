import json

from softwareworkbench.openai import OpenAIProvider
from softwareworkbench.runtime import Decision


def test_openai_adapter_uses_auth_and_structured_output():
    calls = []

    def transport(url, body, headers):
        calls.append((url, json.loads(body), headers))
        return json.dumps({"choices": [{"message": {"content": '{"answer":"ok"}'}}]}).encode()

    result = OpenAIProvider("test-key", base_url="http://openai", transport=transport).implement(
        Decision("implement", {}, "facts"))
    assert result == {"answer": "ok"}
    assert calls[0][2]["authorization"] == "Bearer test-key"
    assert calls[0][1]["temperature"] == 0
