"""OPA/Rego decision engines.

OPA is the authority for deployed policy. ``RegoFixtureEngine`` is a small,
dependency-free policy used by tests and local development. It mirrors the
contract of the Rego document in ``policies/default.rego``.
"""

from __future__ import annotations

from typing import Any, Callable
import asyncio
import json
import urllib.request
import subprocess
import inspect

from .runtime import Decision, ExecutionState, state_input, validate_decision
from .bundle import RegoBundle


def decision_from_result(result: dict[str, Any]) -> Decision:
    try:
        decision = Decision(
            action=result["action"],
            arguments=result.get("arguments", {}),
            rationale=result["rationale"],
            policy_version=result["policy_version"],
        )
        return validate_decision(decision)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("OPA result does not match the decision schema") from exc


class RegoFixtureEngine:
    """Deterministic local substitute for OPA in unit tests."""

    def __init__(self, policy_version: str | None = "rego-fixture-v1", *, max_attempts: int = 3) -> None:
        policy_version = policy_version or "rego-fixture-v1"
        if not policy_version.strip():
            raise ValueError("policy version must not be empty")
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.policy_version = policy_version
        self.max_attempts = max_attempts

    def decide(self, state: ExecutionState) -> Decision:
        if state.completed:
            return Decision("finish", {}, "The goal is already complete.", self.policy_version)
        if state.attempts >= self.max_attempts:
            return Decision("repair", {"reason": "attempt-limit"}, "The retry limit is reached.", self.policy_version)
        if not state.facts:
            return Decision("inspect", {"goal": state.goal}, "Facts are required.", self.policy_version)
        return Decision("implement", {"facts": state.facts}, "Facts are available.", self.policy_version)


class OpaHttpDecisionEngine:
    """Call OPA's ``/v1/data`` API with explicit input and policy path."""

    def __init__(self, endpoint: str, policy_path: str, *, transport: Callable[[str, bytes], bytes] | None = None,
                 max_attempts: int = 3) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.policy_path = policy_path.strip("/")
        self.transport = transport or self._request
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.max_attempts = max_attempts

    @staticmethod
    def _request(url: str, body: bytes) -> bytes:
        request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.read()

    def decide(self, state: ExecutionState) -> Decision:
        decision_input = state_input(state)
        decision_input["max_attempts"] = (state.max_attempts
                                           if state.max_attempts is not None else self.max_attempts)
        payload = json.dumps({"input": decision_input},
                             sort_keys=True).encode()
        raw = self.transport(f"{self.endpoint}/v1/data/{self.policy_path}", payload)
        response = json.loads(raw)
        if not isinstance(response, dict) or not isinstance(response.get("result"), dict):
            raise ValueError("OPA response must contain an object result")
        return decision_from_result(response["result"])


class OpaCliDecisionEngine:
    """Evaluate a Rego bundle with the official ``opa eval`` CLI."""

    def __init__(self, policy_file: str, query: str = "data.softwareworkbench.decision.decision", *,
                 binary: str = "opa", runner: Any | None = None, expected_digest: str | None = None,
                 max_attempts: int = 3) -> None:
        self.policy_file = policy_file
        self.query = query
        self.binary = binary
        self.runner = runner or subprocess.run
        self.expected_digest = expected_digest
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.max_attempts = max_attempts

    def decide(self, state: ExecutionState) -> Decision:
        if self.expected_digest is not None:
            RegoBundle(self.policy_file).verify(self.expected_digest)
        input_data = state_input(state)
        input_data["max_attempts"] = (state.max_attempts
                                       if state.max_attempts is not None else self.max_attempts)
        completed = self.runner([self.binary, "eval", "--format=json", "--data", self.policy_file,
                                 "--stdin-input", self.query], input=json.dumps(input_data),
                                capture_output=True, text=True, check=True)
        try:
            values = json.loads(completed.stdout)["result"][0]["expressions"][0]["value"]
            return decision_from_result(values)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("OPA CLI response does not match the decision schema") from exc


class AsyncOpaHttpDecisionEngine:
    """Run the OPA HTTP adapter without blocking an async runtime."""

    def __init__(self, endpoint: str, policy_path: str, *,
                 transport: Callable[[str, bytes], Any] | None = None,
                 max_attempts: int = 3) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.policy_path = policy_path.strip("/")
        self.transport = transport
        self.engine = OpaHttpDecisionEngine(endpoint, policy_path, transport=transport,
                                            max_attempts=max_attempts)

    async def decide(self, state: ExecutionState) -> Decision:
        is_async_transport = self.transport is not None and (
            inspect.iscoroutinefunction(self.transport) or
            inspect.iscoroutinefunction(getattr(self.transport, "__call__", None))
        )
        if is_async_transport:
            decision_input = state_input(state)
            decision_input["max_attempts"] = (state.max_attempts
                                               if state.max_attempts is not None
                                               else self.engine.max_attempts)
            payload = json.dumps({"input": decision_input},
                                 sort_keys=True).encode()
            raw = self.transport(f"{self.endpoint}/v1/data/{self.policy_path}", payload)
            if inspect.isawaitable(raw):
                raw = await raw
            response = json.loads(raw)
            if not isinstance(response, dict) or not isinstance(response.get("result"), dict):
                raise ValueError("OPA response must contain an object result")
            return decision_from_result(response["result"])
        return await asyncio.to_thread(self.engine.decide, state)


class AsyncOpaCliDecisionEngine:
    """Run OPA CLI evaluation off the event loop."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.engine = OpaCliDecisionEngine(*args, **kwargs)

    async def decide(self, state: ExecutionState) -> Decision:
        return await asyncio.to_thread(self.engine.decide, state)

