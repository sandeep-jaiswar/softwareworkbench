from softwareworkbench.decision_model import DecisionModelEngine, default_feature_encoder
from softwareworkbench.runtime import ExecutionState


def test_default_feature_encoder_is_deterministic_and_bounded():
    state = ExecutionState("goal", {"value": 1})
    first = default_feature_encoder(state)
    assert first == default_feature_encoder(state)
    assert len(first) == 6
    assert all(-1.0 <= value <= 1.0 for value in first)


def test_decision_model_engine_maps_prediction_and_records_diagnostics():
    requests = []

    def request(payload):
        requests.append(payload)
        return {"ok": True, "model_version": "dm-test", "probabilities": [0.1, 0.8, 0.1],
                "top_option": 1, "top_probability": 0.8, "entropy": 0.5, "margin": 0.7}

    engine = DecisionModelEngine(option_actions=("inspect", "implement", "finish"),
                                 dimension=2, request=request,
                                 feature_encoder=lambda state, dimension: [0.25, -0.25])
    decision = engine.decide(ExecutionState("goal"))
    assert decision.action == "implement"
    assert decision.policy_version == "decision-model-v1"
    assert decision.arguments["confidence"] == 0.8
    assert requests[0]["state"] == [0.25, -0.25]


def test_decision_model_engine_abstains_to_inspect_when_uncertain():
    def request(_):
        return {"ok": True, "probabilities": [0.51, 0.49], "top_option": 0,
                "top_probability": 0.51, "entropy": 0.69, "margin": 0.02}

    engine = DecisionModelEngine(option_actions=("implement", "finish"), min_margin=0.1,
                                 request=request)
    decision = engine.decide(ExecutionState("goal"))
    assert decision.action == "inspect"
    assert decision.arguments["abstained"] is True


def test_workbench_factory_wires_decision_model_engine():
    from softwareworkbench import SoftwareWorkbench

    workbench = SoftwareWorkbench.from_decision_model(lambda decision: {}, ["bridge"])
    assert workbench.engine.__class__.__name__ == "DecisionModelEngine"
