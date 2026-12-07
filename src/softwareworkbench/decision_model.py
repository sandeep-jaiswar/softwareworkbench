"""Adapter for the Rust decision-model JSONL bridge."""

from __future__ import annotations

from hashlib import sha256
import json
import subprocess
import threading
from typing import Any, Callable, Sequence
import asyncio

from .runtime import Decision, ExecutionState, state_input


def default_feature_encoder(state: ExecutionState, dimension: int = 6) -> list[float]:
    """Create a deterministic bounded vector from explicit Workbench state.

    Production deployments should replace this with a domain encoder. This fallback is
    intentionally stable and dependency-free, making the bridge usable in shadow mode.
    """
    if dimension < 1:
        raise ValueError("feature dimension must be positive")
    payload = json.dumps(state_input(state), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    digest = sha256(payload.encode("utf-8")).digest()
    values: list[float] = []
    for index in range(dimension):
        start = (index * 2) % len(digest)
        raw = int.from_bytes(digest[start:start + 2], "big")
        values.append((raw / 32767.5) - 1.0)
    return values


class DecisionModelEngine:
    """Use a persistent Rust decision-model bridge as a Workbench decision engine."""

    def __init__(self, command: Sequence[str] | None = None, *, question: int = 0,
                 option_actions: Sequence[str] = ("inspect", "implement", "tool", "finish", "repair"),
                 dimension: int = 6, model_version: str = "decision-model-v1",
                 min_probability: float = 0.0, max_entropy: float | None = None,
                 min_margin: float | None = None,
                 feature_encoder: Callable[[ExecutionState, int], list[float]] | None = None,
                 request: Callable[[dict[str, Any]], dict[str, Any]] | None = None) -> None:
        if not option_actions or any(not isinstance(action, str) or not action for action in option_actions):
            raise ValueError("option_actions must contain non-empty action names")
        if dimension < 1 or not 0.0 <= min_probability <= 1.0:
            raise ValueError("invalid decision-model configuration")
        if max_entropy is not None and max_entropy < 0:
            raise ValueError("max_entropy must be non-negative")
        if min_margin is not None and not 0.0 <= min_margin <= 1.0:
            raise ValueError("min_margin must be between zero and one")
        self.option_actions = tuple(option_actions)
        self.question = question
        self.dimension = dimension
        self.model_version = model_version
        self.min_probability = min_probability
        self.max_entropy = max_entropy
        self.min_margin = min_margin
        self.feature_encoder = feature_encoder or default_feature_encoder
        self._request = request
        self._command = tuple(command) if command is not None else None
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    def _ensure_process(self) -> subprocess.Popen[str]:
        if self._command is None:
            raise RuntimeError("decision-model command is not configured")
        if self._process is None or self._process.poll() is not None:
            self._process = subprocess.Popen(self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        return self._process

    def _call(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if self._request is not None:
                response = self._request(payload)
            else:
                process = self._ensure_process()
                assert process.stdin is not None and process.stdout is not None
                process.stdin.write(json.dumps(payload, sort_keys=True) + "\n")
                process.stdin.flush()
                line = process.stdout.readline()
                if not line:
                    raise RuntimeError("decision-model bridge exited without a response")
                response = json.loads(line)
        if not isinstance(response, dict):
            raise ValueError("decision-model response must be an object")
        if not response.get("ok", False):
            raise RuntimeError(str(response.get("error", "decision-model request failed")))
        return response

    def decide(self, state: ExecutionState) -> Decision:
        features = self.feature_encoder(state, self.dimension)
        if len(features) != self.dimension or any(not isinstance(value, (int, float)) for value in features):
            raise ValueError("feature encoder returned an invalid vector")
        response = self._call({"operation": "predict", "question": self.question, "state": features})
        probabilities = response.get("probabilities")
        top = response.get("top_option")
        if not isinstance(probabilities, list) or not isinstance(top, int) or not 0 <= top < len(self.option_actions):
            raise ValueError("decision-model response has an invalid prediction")
        confidence = float(response.get("top_probability", probabilities[top]))
        entropy = float(response.get("entropy", 0.0))
        margin = float(response.get("margin", 0.0))
        uncertain = confidence < self.min_probability
        if self.max_entropy is not None and entropy > self.max_entropy:
            uncertain = True
        if self.min_margin is not None and margin < self.min_margin:
            uncertain = True
        action = "inspect" if uncertain else self.option_actions[top]
        rationale = (f"decision-model {response.get('model_version', self.model_version)} selected "
                     f"option {top} with probability {confidence:.6f}; entropy={entropy:.6f}, margin={margin:.6f}")
        arguments = {"model_option": top, "probabilities": probabilities,
                     "confidence": confidence, "entropy": entropy, "margin": margin,
                     "escalated": bool(response.get("escalated", False))}
        if uncertain:
            arguments["abstained"] = True
            rationale += "; confidence policy requested inspection"
        return Decision(action, arguments, rationale, self.model_version)

    def observe(self, state: ExecutionState, outcome: int) -> dict[str, Any]:
        features = self.feature_encoder(state, self.dimension)
        return self._call({"operation": "observe", "question": self.question,
                           "state": features, "outcome": outcome})


class AsyncDecisionModelEngine:
    """Non-blocking wrapper around :class:`DecisionModelEngine`."""

    def __init__(self, engine: DecisionModelEngine) -> None:
        self.engine = engine

    async def decide(self, state: ExecutionState) -> Decision:
        return await asyncio.to_thread(self.engine.decide, state)
