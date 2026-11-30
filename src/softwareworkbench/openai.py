"""OpenAI Chat Completions implementation provider."""

from __future__ import annotations

from typing import Any, Callable
import asyncio
import json
import urllib.request

from .controls import TokenBudget, estimate_tokens
from .providers import TokenBudgetExceeded
from .runtime import Decision
from .usage import usage_from_response


class OpenAIProvider:
    def __init__(self, api_key: str, model: str = "gpt-4o-mini", *,
                 base_url: str = "https://api.openai.com", budget: TokenBudget | None = None,
                 transport: Callable[[str, bytes, dict[str, str]], bytes] | None = None) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.budget = budget or TokenBudget(4096, 1024)
        self.transport = transport or self._request

    @staticmethod
    def _request(url: str, body: bytes, headers: dict[str, str]) -> bytes:
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()

    def implement(self, decision: Decision) -> dict[str, Any]:
        request_text = json.dumps({"action": decision.action, "arguments": decision.arguments}, sort_keys=True)
        if estimate_tokens("Return one JSON object only. Do not add markdown." + request_text) > self.budget.input_tokens:
            raise TokenBudgetExceeded("input token budget exceeded")
        body = {"model": self.model, "temperature": 0, "max_tokens": self.budget.output_tokens,
                "response_format": {"type": "json_object"}, "messages": [
                    {"role": "system", "content": "Return one JSON object only. Do not add markdown."},
                    {"role": "user", "content": json.dumps({"action": decision.action,
                                                                "arguments": decision.arguments}, sort_keys=True)},
                ]}
        headers = {"content-type": "application/json", "authorization": f"Bearer {self.api_key}"}
        raw = self.transport(f"{self.base_url}/v1/chat/completions", json.dumps(body, sort_keys=True).encode(), headers)
        response = json.loads(raw)
        self.last_usage = usage_from_response(response)
        if self.last_usage is not None and (self.last_usage.input_tokens > self.budget.input_tokens or
                self.last_usage.output_tokens > self.budget.output_tokens):
            raise TokenBudgetExceeded("provider-reported token budget exceeded")
        try:
            content = response["choices"][0]["message"]["content"]
            result = json.loads(content) if isinstance(content, str) else content
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("OpenAI response is not valid structured output") from exc
        if not isinstance(result, dict):
            raise ValueError("OpenAI output must be an object")
        if estimate_tokens(json.dumps(result, sort_keys=True)) > self.budget.output_tokens:
            raise TokenBudgetExceeded("output token budget exceeded")
        return result


class AsyncOpenAIProvider:
    """Non-blocking wrapper for the deterministic OpenAI adapter."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.provider = OpenAIProvider(*args, **kwargs)

    async def implement(self, decision: Decision) -> dict[str, Any]:
        result = await asyncio.to_thread(self.provider.implement, decision)
        self.last_usage = getattr(self.provider, "last_usage", None)
        return result

