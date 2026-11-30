from softwareworkbench.bundle import RegoBundle
from softwareworkbench.healing import SelfHealer
from softwareworkbench.learning import DspyOfflineLearner, LearningProposalStore


def test_learning_proposal_requires_explicit_approval(tmp_path):
    class Optimizer:
        def compile(self, program, trainset):
            return {"examples": len(trainset)}

    proposal = DspyOfflineLearner(Optimizer(), evaluator=lambda _: 0.9).propose(
        "program", [1], source_policy="rego-v1")
    store = LearningProposalStore(tmp_path / "proposals.jsonl")
    store.put(proposal)
    assert store.latest(proposal.proposal_id).status == "proposed"
    approved = store.approve(proposal.proposal_id)
    assert approved.status == "approved"
    assert store.latest(proposal.proposal_id).status == "approved"


def test_self_healer_only_returns_known_bounded_actions():
    healer = SelfHealer(max_attempts=2)
    assert healer.validate(healer.plan("TimeoutError", 1)).name == "retry"
    assert healer.plan("ValueError", 1).name == "reduce_context"
    assert healer.plan("TokenBudgetExceeded", 1).name == "reduce_context"
    assert healer.plan("RuntimeError", 2).name == "stop"


def test_reduce_context_repair_is_deterministic_and_bounded():
    healer = SelfHealer()
    facts = {"context": [1, 2, 3, 4]}
    healer.apply(healer.plan("ValueError", 1), facts)
    assert facts["context"] == [1, 2]


def test_rego_bundle_detects_policy_changes(tmp_path):
    policy = tmp_path / "policy.rego"
    policy.write_text("package test\n", encoding="utf-8")
    bundle = RegoBundle(policy)
    digest = bundle.digest()
    bundle.verify(digest)
    policy.write_text("package changed\n", encoding="utf-8")
    try:
        bundle.verify(digest)
    except ValueError as error:
        assert "integrity" in str(error)
    else:
        raise AssertionError("changed policy was accepted")
