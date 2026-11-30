"""Small deterministic SWRL-style and ODRL-style evaluators.

These are intentionally bounded subsets. Deployments can inject complete engines
through ``SemanticToolchain`` when they need the full standards surface.
"""

from __future__ import annotations

from typing import Any


def apply_swrl(facts: dict[str, Any], rules: list[dict[str, dict[str, Any]]], *, max_rounds: int = 16) -> dict[str, Any]:
    if not isinstance(facts, dict):
        raise TypeError("SWRL facts must be an object")
    if not isinstance(rules, list):
        raise TypeError("SWRL rules must be a list")
    if isinstance(max_rounds, bool) or not isinstance(max_rounds, int) or max_rounds < 1:
        raise ValueError("SWRL max_rounds must be a positive integer")
    result = dict(facts)
    for _ in range(max_rounds):
        changed = False
        for rule in rules:
            if not isinstance(rule, dict):
                raise TypeError("each SWRL rule must be an object")
            condition = rule.get("if", {})
            consequence = rule.get("then", {})
            if not isinstance(condition, dict) or not isinstance(consequence, dict):
                raise TypeError("SWRL rule if and then values must be objects")
            if all(result.get(key) == value for key, value in condition.items()):
                for key, value in sorted(consequence.items()):
                    if result.get(key) != value:
                        result[key] = value
                        changed = True
        if not changed:
            return result
    raise RuntimeError("SWRL inference exceeded the deterministic round limit")


def odrl_authorize(request: dict[str, Any], policy: dict[str, Any]) -> bool:
    if not isinstance(request, dict):
        raise TypeError("ODRL request must be an object")
    if not isinstance(policy, dict):
        raise TypeError("ODRL policy must be an object")
    permissions = policy.get("permission", [])
    prohibitions = policy.get("prohibition", [])
    if not isinstance(permissions, list) or not isinstance(prohibitions, list):
        raise TypeError("ODRL permission and prohibition values must be lists")

    def matches(rule: dict[str, Any]) -> bool:
        if not isinstance(rule, dict):
            raise TypeError("each ODRL rule must be an object")
        return all(request.get(key) == value for key, value in rule.items())

    if any(matches(rule) for rule in prohibitions):
        return False
    return any(matches(rule) for rule in permissions)

