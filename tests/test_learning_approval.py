import json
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


def test_learning_proposal_store_writes_durable_jsonl_record(tmp_path):
    store = LearningProposalStore(tmp_path / "proposals.jsonl")
    item = proposal([{"run": "durable"}])
    store.put(item)
    assert store.latest(item.proposal_id).status == "proposed"
    assert len((tmp_path / "proposals.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_learning_proposal_store_rejects_tampered_records(tmp_path):
    store = LearningProposalStore(tmp_path / "proposals.jsonl")
    item = proposal([{"run": "tamper"}])
    store.put(item)
    path = tmp_path / "proposals.jsonl"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["metric"] = 1.0
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="integrity"):
        store.latest(item.proposal_id)


def test_concurrent_approval_allows_only_one_transition(tmp_path):
    import concurrent.futures

    store = LearningProposalStore(tmp_path / "proposals.jsonl")
    item = proposal([{"run": "concurrent"}])
    store.put(item)

    def approve():
        try:
            store.approve(item.proposal_id, minimum_metric=0.8, require_evidence=True)
            return "approved"
        except ValueError:
            return "rejected"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: approve(), range(2)))
    assert sorted(results) == ["approved", "rejected"]
