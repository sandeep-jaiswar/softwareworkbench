"""Runtime capability discovery for optional framework integrations."""

from __future__ import annotations

import importlib.util


CAPABILITIES = {
    "pydantic": "pydantic",
    "sparql": "rdflib",
    "shacl": "pyshacl",
    "dspy": "dspy",
    "langchain": "langchain_core",
    "langgraph": "langgraph",
    "swrl": "softwareworkbench.semantic_logic",
    "odrl": "softwareworkbench.semantic_logic",
    "prov-o": "softwareworkbench.semantic",
    "opa-rego": "softwareworkbench.rego",
    "qwen3": "softwareworkbench.qwen",
    "openai": "softwareworkbench.openai",
    "anthropic": "softwareworkbench.anthropic",
    "mcp": "softwareworkbench.mcp",
    "cloud-events": "softwareworkbench.cloudevents",
}


def available() -> dict[str, bool]:
    return {name: importlib.util.find_spec(module) is not None for name, module in CAPABILITIES.items()}


def require(*names: str) -> None:
    state = available()
    missing = [name for name in names if not state.get(name, False)]
    if missing:
        raise RuntimeError("missing optional capabilities: " + ", ".join(sorted(missing)))

