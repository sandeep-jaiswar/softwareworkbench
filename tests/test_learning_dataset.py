import pytest

from softwareworkbench.learning import DspyOfflineLearner, LearningDataset
from softwareworkbench.runtime import Event


def test_learning_dataset_pairs_decisions_with_effect_outcomes():
    events = (
        Event("decision.made", {"decision": {"action": "inspect"}}),
        Event("effect.succeeded", {"action": "inspect", "result": {"facts": "seen"}}),
        Event("decision.made", {"decision": {"action": "implement"}}),
        Event("effect.failed", {"action": "implement", "error": "TimeoutError"}),
    )
    dataset = LearningDataset.from_events(events)
    assert [item["outcome"] for item in dataset.examples] == ["effect.succeeded", "effect.failed"]
    assert dataset.as_dspy_examples()[1]["error"] == "TimeoutError"
    assert dataset.version.startswith("dataset-v1-")
    assert len(dataset.source_event_ids) == 2


def test_learning_dataset_dependency_free_examples_are_plain_mappings():
    dataset = LearningDataset.from_events((
        Event("decision.made", {"decision": {"action": "inspect"}}),
        Event("effect.succeeded", {"result": {"facts": "seen"}}),
    ))
    examples = dataset.as_dspy_examples()
    assert isinstance(examples[0], dict)
    assert examples[0]["outcome"] == "effect.succeeded"


def test_learning_dataset_record_round_trips_and_rejects_tampering(tmp_path):
    dataset = LearningDataset.from_events((
        Event("decision.made", {"decision": {"action": "inspect"}}),
        Event("effect.succeeded", {"result": {"facts": "seen"}}),
    ))
    path = tmp_path / "dataset.jsonl"
    dataset.write(path)
    import json
    record = json.loads(path.read_text(encoding="utf-8"))
    assert LearningDataset.from_record(record).version == dataset.version
    record["examples"][0]["outcome"] = "effect.failed"
    with pytest.raises(ValueError, match="integrity"):
        LearningDataset.from_record(record)


def test_learning_dataset_can_build_native_dspy_examples_without_required_dependency(monkeypatch):
    class Example:
        def __init__(self, **values):
            self.values = values
            self.inputs = ()

        def with_inputs(self, *fields):
            self.inputs = fields
            return self

    import sys
    import types
    monkeypatch.setitem(sys.modules, "dspy", types.SimpleNamespace(Example=Example))
    dataset = LearningDataset.from_events((
        Event("decision.made", {"run_id": "r", "decision": {"action": "inspect"},
                                 "state": {"facts": {}}}),
        Event("effect.succeeded", {"run_id": "r", "result": {"facts": "seen"}}),
    ))
    example = dataset.as_dspy_examples(native=True)[0]
    assert example.inputs == ("decision", "state")


def test_dspy_proposal_contains_hashed_evidence():
    class Optimizer:
        def compile(self, program, trainset):
            return program

    proposal = DspyOfflineLearner(Optimizer(), evaluator=lambda _: 1.0).propose(
        "program", [], source_policy="rego-v1", evidence=[{"run": "abc"}])
    assert len(proposal.evidence) == 1
    assert len(proposal.evidence[0]) == 64


def test_dspy_proposal_records_dataset_version():
    class Optimizer:
        def compile(self, program, trainset):
            return program

    dataset = LearningDataset.from_events((
        Event("decision.made", {"decision": {"action": "inspect"}}),
        Event("effect.succeeded", {"result": {"facts": "seen"}}),
    ))
    proposal = DspyOfflineLearner(Optimizer(), evaluator=lambda _: 1.0).propose(
        "program", dataset, source_policy="rego-v1")
    assert proposal.dataset_version == dataset.version


def test_dspy_proposal_fingerprint_does_not_use_object_address():
    class Candidate:
        def __init__(self, value):
            self.value = value

    class Optimizer:
        def compile(self, program, trainset):
            return Candidate(program)

    learner = DspyOfflineLearner(Optimizer(), evaluator=lambda _: 1.0)
    first = learner.propose("program", [], source_policy="rego-v1")
    second = learner.propose("program", [], source_policy="rego-v1")
    assert first.proposal_id == second.proposal_id


def test_learning_api_is_exported_from_package():
    from softwareworkbench import DspyOfflineLearner, LearningProposal

    assert DspyOfflineLearner is not None
    assert LearningProposal is not None


def test_learning_dataset_does_not_cross_pair_concurrent_runs():
    events = (
        Event("decision.made", {"run_id": "a", "decision": {"action": "inspect"}}),
        Event("decision.made", {"run_id": "b", "decision": {"action": "implement"}}),
        Event("effect.succeeded", {"run_id": "a", "result": {"a": 1}}),
        Event("effect.failed", {"run_id": "b", "error": "TimeoutError"}),
    )
    dataset = LearningDataset.from_events(events)
    assert [(item["run_id"], item["decision"]["action"]) for item in dataset.examples] == [
        ("a", "inspect"), ("b", "implement")
    ]


def test_learning_dataset_pairs_multiple_steps_in_one_run_in_order():
    events = (
        Event("decision.made", {"run_id": "run", "decision": {"action": "inspect"}}),
        Event("decision.made", {"run_id": "run", "decision": {"action": "implement"}}),
        Event("effect.succeeded", {"run_id": "run", "action": "inspect", "result": {"facts": 1}}),
        Event("effect.failed", {"run_id": "run", "action": "implement", "error": "TimeoutError"}),
    )
    dataset = LearningDataset.from_events(events)
    assert [item["decision"]["action"] for item in dataset.examples] == ["inspect", "implement"]


def test_learning_dataset_preserves_provider_identity():
    dataset = LearningDataset.from_events((
        Event("decision.made", {"run_id": "run", "decision": {"action": "implement"}}),
        Event("effect.failed", {"run_id": "run", "provider": "Primary", "error": "RuntimeError"}),
    ))
    assert dataset.examples[0]["provider"] == "Primary"


def test_learning_dataset_preserves_decision_state():
    dataset = LearningDataset.from_events((
        Event("decision.made", {
            "run_id": "run", "decision": {"action": "implement"},
            "state": {"goal": "goal", "facts": {"role": "admin"}, "attempts": 0},
        }),
        Event("effect.succeeded", {"run_id": "run", "result": {"answer": "ok"}}),
    ))
    assert dataset.examples[0]["state"]["facts"] == {"role": "admin"}
