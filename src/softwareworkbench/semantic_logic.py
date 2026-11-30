"""Small deterministic SWRL-style and ODRL-style evaluators.

These are intentionally bounded subsets. Deployments can inject complete engines
through ``SemanticToolchain`` when they need the full standards surface.
"""

from __future__ import annotations

from typing import Any


def apply_swrl(facts: dict[str, Any], rules: list[dict[str, dict[str, Any]]], *, max_rounds: int = 16) -> dict[str, Any]:
    result = dict(facts)
    for _ in range(max_rounds):
        changed = False
        for rule in rules:
            condition = rule.get("if", {})
            consequence = rule.get("then", {})
            if all(result.get(key) == value for key, value in condition.items()):
                for key, value in sorted(consequence.items()):
                    if result.get(key) != value:
                        result[key] = value
                        changed = True
        if not changed:
            return result
    raise RuntimeError("SWRL inference exceeded the deterministic round limit")


def odrl_authorize(request: dict[str, Any], policy: dict[str, Any]) -> bool:
    def matches(rule: dict[str, Any]) -> bool:
        return all(request.get(key) == value for key, value in rule.items())

    if any(matches(rule) for rule in policy.get("prohibition", [])):
        return False
    return any(matches(rule) for rule in policy.get("permission", []))

