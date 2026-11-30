"""Safe offline learning artifacts for DSPy-style optimization."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Callable
import json
from pathlib import Path

from .runtime import canonical


@dataclass(frozen=True)
class LearningProposal:
    proposal_id: str
    source_policy: str
    candidate_policy: str
    metric: float
    evidence: tuple[str, ...]
    status: str = "proposed"

    def record(self) -> dict[str, Any]:
        return {"proposal_id": self.proposal_id, "source_policy": self.source_policy,
                "candidate_policy": self.candidate_policy, "metric": self.metric,
                "evidence": list(self.evidence), "status": self.status}


class LearningProposalStore:
    """Append-only proposal registry. Approval is explicit and auditable."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def put(self, proposal: LearningProposal) -> None:
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(canonical(proposal.record()) + "\n")

    def latest(self, proposal_id: str) -> LearningProposal:
        found = None
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                if record["proposal_id"] == proposal_id:
                    found = LearningProposal(record["proposal_id"], record["source_policy"],
                                             record["candidate_policy"], record["metric"],
                                             tuple(record["evidence"]), record["status"])
        if found is None:
            raise KeyError(proposal_id)
        return found

    def approve(self, proposal_id: str) -> LearningProposal:
        proposal = self.latest(proposal_id)
        if proposal.status != "proposed":
            raise ValueError("only proposed learning artifacts can be approved")
        approved = LearningProposal(proposal.proposal_id, proposal.source_policy,
                                    proposal.candidate_policy, proposal.metric,
                                    proposal.evidence, "approved")
        self.put(approved)
        return approved


class DspyOfflineLearner:
    """Wrap a DSPy optimizer without allowing it to deploy policy automatically."""

    def __init__(self, optimizer: Any, *, evaluator: Callable[[Any], float]) -> None:
        self.optimizer = optimizer
        self.evaluator = evaluator

    def propose(self, program: Any, trainset: list[Any], *, source_policy: str) -> LearningProposal:
        candidate = self.optimizer.compile(program, trainset=trainset)
        metric = float(self.evaluator(candidate))
        candidate_policy = canonical({"program": repr(candidate), "metric": metric})
        proposal_id = sha256(canonical({"source": source_policy, "candidate": candidate_policy}).encode()).hexdigest()
        return LearningProposal(proposal_id, source_policy, candidate_policy, metric, tuple())

