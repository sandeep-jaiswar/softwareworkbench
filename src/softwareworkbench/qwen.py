"""OpenAI-compatible implementation providers and Qwen3 specializations."""

from __future__ import annotations

from typing import Any, Callable
import asyncio
import json
import inspect
import re
import urllib.request

from .runtime import Decision
from .controls import TokenBudget, estimate_tokens
from .providers import TokenBudgetExceeded
from .usage import usage_from_response


def _openai_compatible_base_url(base_url: str) -> str:
    """Accept either an endpoint host or an endpoint that already includes /v1."""
    normalized = base_url.rstrip("/")
    return normalized if normalized.lower().endswith("/v1") else normalized + "/v1"


def _decode_json_content(content: Any) -> Any:
    """Remove optional Qwen reasoning markup before strict JSON decoding."""
    if not isinstance(content, str):
        return content
    text = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL | re.IGNORECASE).strip()
    if text.startswith("```") and text.endswith("```"):
        text = text[3:-3].strip()
        if text.lower().startswith("json"):
            text = text[4:].lstrip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise
        return json.loads(text[start:end + 1])


class OpenAICompatibleProvider:
    def __init__(self, base_url: str, model: str, *, budget: TokenBudget | None = None,
                 transport: Callable[[str, bytes], bytes] | None = None) -> None:
        self.base_url = _openai_compatible_base_url(base_url)
        self.model = model
        self.budget = budget or TokenBudget(4096, 1024)
        self.transport = transport or self._request

    @staticmethod
    def _request(url: str, body: bytes) -> bytes:
        request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()

    def implement(self, decision: Decision) -> dict[str, Any]:
        request_text = json.dumps({"action": decision.action, "arguments": decision.arguments}, sort_keys=True)
        if estimate_tokens("Return a JSON object only. Do not add markdown." + request_text) > self.budget.input_tokens:
            raise TokenBudgetExceeded("input token budget exceeded")
        body = {"model": self.model, "temperature": 0, "max_tokens": self.budget.output_tokens, "messages": [
            {"role": "system", "content": "Return a JSON object only. Do not add markdown."},
            {"role": "user", "content": json.dumps({"action": decision.action, "arguments": decision.arguments}, sort_keys=True)},
        ], "response_format": {"type": "json_object"}}
        raw = self.transport(f"{self.base_url}/chat/completions", json.dumps(body, sort_keys=True).encode())
        response = json.loads(raw)
        self.last_usage = usage_from_response(response)
        if self.last_usage is not None and (self.last_usage.input_tokens > self.budget.input_tokens or
                self.last_usage.output_tokens > self.budget.output_tokens):
            raise TokenBudgetExceeded("provider-reported token budget exceeded")
        try:
            content = response["choices"][0]["message"]["content"]
            result = _decode_json_content(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("OpenAI-compatible response is not valid structured output") from exc
        if not isinstance(result, dict):
            raise ValueError("Qwen3 output must be an object")
        if estimate_tokens(json.dumps(result, sort_keys=True)) > self.budget.output_tokens:
            raise TokenBudgetExceeded("output token budget exceeded")
        return result


class Qwen3Provider(OpenAICompatibleProvider):
    def __init__(self, base_url: str, model: str = "Qwen/Qwen3-8B", *, budget: TokenBudget | None = None,
                 transport: Callable[[str, bytes], bytes] | None = None) -> None:
        super().__init__(base_url, model, budget=budget, transport=transport)


class VllmQwen3Provider(Qwen3Provider):
    """vLLM uses the OpenAI-compatible endpoint without special handling."""


class SglangQwen3Provider(Qwen3Provider):
    """SGLang uses the same OpenAI-compatible endpoint contract."""


class AsyncOpenAICompatibleProvider:
    """Async OpenAI-compatible provider for non-blocking local model calls."""

    def __init__(self, base_url: str, model: str, *, budget: TokenBudget | None = None,
                 transport: Callable[[str, bytes], Any] | None = None) -> None:
        self.base_url = _openai_compatible_base_url(base_url)
        self.model = model
        self.budget = budget or TokenBudget(4096, 1024)
        self._default_transport = transport is None
        self.transport = transport or OpenAICompatibleProvider._request

    async def implement(self, decision: Decision) -> dict[str, Any]:
        request_text = json.dumps({"action": decision.action, "arguments": decision.arguments}, sort_keys=True)
        if estimate_tokens("Return a JSON object only. Do not add markdown." + request_text) > self.budget.input_tokens:
            raise TokenBudgetExceeded("input token budget exceeded")
        body = {"model": self.model, "temperature": 0, "max_tokens": self.budget.output_tokens, "messages": [
            {"role": "system", "content": "Return a JSON object only. Do not add markdown."},
            {"role": "user", "content": json.dumps({"action": decision.action,
                                                        "arguments": decision.arguments}, sort_keys=True)},
        ], "response_format": {"type": "json_object"}}
        url = f"{self.base_url}/chat/completions"
        encoded = json.dumps(body, sort_keys=True).encode()
        raw = await asyncio.to_thread(self.transport, url, encoded) if self._default_transport else self.transport(url, encoded)
        if inspect.isawaitable(raw):
            raw = await raw
        response = json.loads(raw)
        self.last_usage = usage_from_response(response)
        if self.last_usage is not None and (self.last_usage.input_tokens > self.budget.input_tokens or
                self.last_usage.output_tokens > self.budget.output_tokens):
            raise TokenBudgetExceeded("provider-reported token budget exceeded")
        try:
            content = response["choices"][0]["message"]["content"]
            result = _decode_json_content(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("OpenAI-compatible response is not valid structured output") from exc
        if not isinstance(result, dict):
            raise ValueError("Qwen3 output must be an object")
        if estimate_tokens(json.dumps(result, sort_keys=True)) > self.budget.output_tokens:
            raise TokenBudgetExceeded("output token budget exceeded")
        return result


class AsyncQwen3Provider(AsyncOpenAICompatibleProvider):
    def __init__(self, base_url: str, model: str = "Qwen/Qwen3-8B", *, budget: TokenBudget | None = None,
                 transport: Callable[[str, bytes], Any] | None = None) -> None:
        super().__init__(base_url, model, budget=budget, transport=transport)


class AsyncVllmQwen3Provider(AsyncQwen3Provider):
    """Async vLLM OpenAI-compatible Qwen3 adapter."""


class AsyncSglangQwen3Provider(AsyncQwen3Provider):
    """Async SGLang OpenAI-compatible Qwen3 adapter."""

