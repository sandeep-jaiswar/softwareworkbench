"""Safe offline learning artifacts for DSPy-style optimization."""

from __future__ import annotations

from dataclasses import dataclass
from collections import deque
from hashlib import sha256
from typing import Any, Callable
import json
import math
from pathlib import Path
import os
import threading

from .runtime import canonical
from .runtime import Event


def _stable_candidate(value: Any) -> Any:
    """Convert common optimizer outputs into a deterministic JSON-like value."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _stable_candidate(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]))}
    if isinstance(value, (list, tuple)):
        return [_stable_candidate(item) for item in value]
    for method_name in ("model_dump", "to_dict", "dump_state"):
        method = getattr(value, method_name, None)
        if callable(method):
            try:
                return _stable_candidate(method())
            except TypeError:
                continue
    if hasattr(value, "__dict__"):
        return {str(key): _stable_candidate(item) for key, item in sorted(vars(value).items())
                if not str(key).startswith("_")}
    return {"type": f"{type(value).__module__}.{type(value).__qualname__}"}


class LearningDataset:
    """Build stable offline examples from decision/effect event pairs."""

    def __init__(self, examples: tuple[dict[str, Any], ...], *, version: str = "dataset-v1",
                 source_event_ids: tuple[str, ...] = ()) -> None:
        self.examples = examples
        self.version = version
        self.source_event_ids = source_event_ids

    @classmethod
    def from_events(cls, events: list[Event] | tuple[Event, ...]) -> "LearningDataset":
        examples: list[dict[str, Any]] = []
        source_event_ids: list[str] = []
        pending: dict[str, deque[dict[str, Any]]] = {}
        for event in events:
            run_id = str(event.payload.get("run_id", ""))
            if event.kind == "decision.made":
                pending.setdefault(run_id, deque()).append({
                    "decision": event.payload["decision"],
                    "state": event.payload.get("state"),
                })
            elif run_id in pending and pending[run_id] and event.kind in {"effect.succeeded", "effect.failed"}:
                selected = pending[run_id].popleft()
                example = {"decision": selected["decision"], "outcome": event.kind,
                                 "result": event.payload.get("result"),
                                 "error": event.payload.get("error"),
                                 "provider": event.payload.get("provider")}
                if selected["state"] is not None:
                    example["state"] = selected["state"]
                if run_id:
                    example["run_id"] = run_id
                examples.append(example)
                source_event_ids.append(event.event_id or sha256(canonical(event.payload).encode()).hexdigest())
        version = "dataset-v1-" + sha256(canonical({
            "source_event_ids": source_event_ids, "examples": examples,
        }).encode()).hexdigest()
        return cls(tuple(examples), version=version, source_event_ids=tuple(source_event_ids))

    def as_dspy_examples(self, *, native: bool = False) -> list[Any]:
        """Return stable mappings or native ``dspy.Example`` values when requested."""
        examples = [dict(example) for example in self.examples]
        if not native:
            return examples
        try:
            import dspy
        except ImportError:
            return examples
        native_examples = []
        for example in examples:
            item = dspy.Example(**example)
            input_fields = ["decision"]
            if "state" in example:
                input_fields.append("state")
            with_inputs = getattr(item, "with_inputs", None)
            native_examples.append(with_inputs(*input_fields) if callable(with_inputs) else item)
        return native_examples

    def record(self) -> dict[str, Any]:
        return {"version": self.version, "source_event_ids": list(self.source_event_ids),
                "examples": [dict(example) for example in self.examples]}

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "LearningDataset":
        try:
            source_event_ids = tuple(str(item) for item in record["source_event_ids"])
            examples = tuple(dict(item) for item in record["examples"])
            version = str(record["version"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("invalid learning dataset record") from exc
        expected = "dataset-v1-" + sha256(canonical({
            "source_event_ids": list(source_event_ids), "examples": list(examples),
        }).encode()).hexdigest()
        if version != expected:
            raise ValueError("learning dataset integrity check failed")
        return cls(examples, version=version, source_event_ids=source_event_ids)

    def write(self, path: str | Path) -> None:
        """Write one canonical, durable JSON record for offline training."""
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("w", encoding="utf-8") as stream:
            stream.write(canonical(self.record()) + "\n")
            stream.flush()
            os.fsync(stream.fileno())


@dataclass(frozen=True)
class LearningProposal:
    proposal_id: str
    source_policy: str
    candidate_policy: str
    metric: float
    evidence: tuple[str, ...]
    status: str = "proposed"
    dataset_version: str = ""

    def _body(self) -> dict[str, Any]:
        return {"proposal_id": self.proposal_id, "source_policy": self.source_policy,
                "candidate_policy": self.candidate_policy, "metric": self.metric,
                "evidence": list(self.evidence), "status": self.status,
                "dataset_version": self.dataset_version}

    def record(self) -> dict[str, Any]:
        body = self._body()
        body["integrity"] = sha256(canonical(body).encode()).hexdigest()
        return body

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "LearningProposal":
        if not isinstance(record, dict):
            raise ValueError("invalid learning proposal record")
        try:
            proposal = cls(
                str(record["proposal_id"]), str(record["source_policy"]),
                str(record["candidate_policy"]), float(record["metric"]),
                tuple(str(item) for item in record["evidence"]),
                str(record["status"]), str(record.get("dataset_version", "")),
            )
            integrity = str(record["integrity"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("invalid learning proposal record") from exc
        if not proposal.proposal_id or proposal.status not in {"proposed", "approved"}:
            raise ValueError("invalid learning proposal record")
        if not math.isfinite(proposal.metric):
            raise ValueError("learning proposal metric must be finite")
        if integrity != proposal.record()["integrity"]:
            raise ValueError("learning proposal integrity check failed")
        return proposal


class LearningProposalStore:
    """Append-only proposal registry. Approval is explicit and auditable."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def put(self, proposal: LearningProposal) -> None:
        with self._lock, self.path.open("a", encoding="utf-8") as stream:
            self._append_unlocked(stream, proposal)

    @staticmethod
    def _append_unlocked(stream: Any, proposal: LearningProposal) -> None:
        stream.write(canonical(proposal.record()) + "\n")
        stream.flush()
        os.fsync(stream.fileno())

    def latest(self, proposal_id: str) -> LearningProposal:
        with self._lock:
            return self._latest_unlocked(proposal_id)

    def _latest_unlocked(self, proposal_id: str) -> LearningProposal:
        found = None
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                if record["proposal_id"] == proposal_id:
                    found = LearningProposal.from_record(record)
        if found is None:
            raise KeyError(proposal_id)
        return found

    def approve(self, proposal_id: str, *, minimum_metric: float | None = None,
                require_evidence: bool = False) -> LearningProposal:
        with self._lock:
            proposal = self._latest_unlocked(proposal_id)
            if proposal.status != "proposed":
                raise ValueError("only proposed learning artifacts can be approved")
            if minimum_metric is not None and proposal.metric < minimum_metric:
                raise ValueError("learning proposal metric is below approval threshold")
            if require_evidence and not proposal.evidence:
                raise ValueError("learning proposal requires evidence")
            approved = LearningProposal(proposal.proposal_id, proposal.source_policy,
                                        proposal.candidate_policy, proposal.metric,
                                        proposal.evidence, "approved", proposal.dataset_version)
            with self.path.open("a", encoding="utf-8") as stream:
                self._append_unlocked(stream, approved)
            return approved


class DspyOfflineLearner:
    """Wrap a DSPy optimizer without allowing it to deploy policy automatically."""

    def __init__(self, optimizer: Any, *, evaluator: Callable[[Any], float]) -> None:
        self.optimizer = optimizer
        self.evaluator = evaluator

    def propose(self, program: Any, trainset: list[Any], *, source_policy: str,
                evidence: list[Any] | tuple[Any, ...] = ()) -> LearningProposal:
        dataset_version = getattr(trainset, "version", "")
        if isinstance(trainset, LearningDataset):
            native = False
            try:
                import dspy  # noqa: F401
                native = self.optimizer.__class__.__module__.split(".", 1)[0] == "dspy"
            except ImportError:
                pass
            examples = trainset.as_dspy_examples(native=native)
        else:
            examples = trainset
        candidate = self.optimizer.compile(program, trainset=examples)
        metric = float(self.evaluator(candidate))
        candidate_policy = canonical({"program": _stable_candidate(candidate), "metric": metric,
                                      "dataset_version": dataset_version})
        proposal_id = sha256(canonical({"source": source_policy, "candidate": candidate_policy}).encode()).hexdigest()
        evidence_ids = tuple(sha256(canonical(item).encode()).hexdigest() for item in evidence)
        return LearningProposal(proposal_id, source_policy, candidate_policy, metric, evidence_ids,
                                dataset_version=dataset_version)

