import pytest

from softwareworkbench.learning import DspyOfflineLearner, LearningProposalStore


class Optimizer:
    def compile(self, program, trainset):
        return program


def proposal(evidence=()):
    return DspyOfflineLearner(Optimizer(), evaluator=lambda _: 0.8).propose(
        "program", [], source_policy="rego-v1", evidence=evidence)


def test_learning_approval_can_require_metric_and_evidence(tmp_path):
    store = LearningProposalStore(tmp_path / "proposals.jsonl")
    item = proposal([{"run": "1"}])
    store.put(item)
    with pytest.raises(ValueError, match="threshold"):
        store.approve(item.proposal_id, minimum_metric=0.9)
    approved = store.approve(item.proposal_id, minimum_metric=0.8, require_evidence=True)
    assert approved.status == "approved"


def test_learning_approval_rejects_missing_evidence_when_required(tmp_path):
    store = LearningProposalStore(tmp_path / "proposals.jsonl")
    item = proposal()
    store.put(item)
    with pytest.raises(ValueError, match="evidence"):
        store.approve(item.proposal_id, require_evidence=True)
