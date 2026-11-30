"""OPA/Rego decision engines.

OPA is the authority for deployed policy. ``RegoFixtureEngine`` is a small,
dependency-free policy used by tests and local development. It mirrors the
contract of the Rego document in ``policies/default.rego``.
"""

from __future__ import annotations

from typing import Any, Callable
import json
import urllib.request

from .runtime import Decision, ExecutionState


def decision_from_result(result: dict[str, Any]) -> Decision:
    try:
        return Decision(
            action=result["action"],
            arguments=result.get("arguments", {}),
            rationale=result["rationale"],
            policy_version=result["policy_version"],
        )
    except (KeyError, TypeError) as exc:
        raise ValueError("OPA result does not match the decision schema") from exc


class RegoFixtureEngine:
    """Deterministic local substitute for OPA in unit tests."""

    def decide(self, state: ExecutionState) -> Decision:
        if state.completed:
            return Decision("finish", {}, "The goal is already complete.", "rego-fixture-v1")
        if state.attempts >= 3:
            return Decision("repair", {"reason": "attempt-limit"}, "The retry limit is reached.", "rego-fixture-v1")
        if not state.facts:
            return Decision("inspect", {"goal": state.goal}, "Facts are required.", "rego-fixture-v1")
        return Decision("implement", {"facts": state.facts}, "Facts are available.", "rego-fixture-v1")


class OpaHttpDecisionEngine:
    """Call OPA's ``/v1/data`` API with explicit input and policy path."""

    def __init__(self, endpoint: str, policy_path: str, *, transport: Callable[[str, bytes], bytes] | None = None) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.policy_path = policy_path.strip("/")
        self.transport = transport or self._request

    @staticmethod
    def _request(url: str, body: bytes) -> bytes:
        request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.read()

    def decide(self, state: ExecutionState) -> Decision:
        payload = json.dumps({"input": {"goal": state.goal, "facts": state.facts,
                                          "attempts": state.attempts, "completed": state.completed}},
                             sort_keys=True).encode()
        raw = self.transport(f"{self.endpoint}/v1/data/{self.policy_path}", payload)
        response = json.loads(raw)
        if not isinstance(response, dict) or not isinstance(response.get("result"), dict):
            raise ValueError("OPA response must contain an object result")
        return decision_from_result(response["result"])

