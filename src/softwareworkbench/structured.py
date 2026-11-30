"""Deterministic decoding for provider structured-output responses."""

from __future__ import annotations

from typing import Any
import json
import re


def decode_json_content(content: Any) -> Any:
    """Decode JSON after removing optional reasoning and markdown wrappers."""
    if not isinstance(content, str):
        return content
    text = re.sub(r"<think>.*?</think>", "", content,
                  flags=re.DOTALL | re.IGNORECASE).strip()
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
