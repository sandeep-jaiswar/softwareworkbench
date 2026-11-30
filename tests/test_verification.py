import pytest

from softwareworkbench.adapters import LangChainRunnableProvider, LangGraphProvider
from softwareworkbench.runtime import Decision
from softwareworkbench.verification import ResultVerifier, VerifiedProvider
from softwareworkbench.usage import Usage


class Runnable:
    last_usage = Usage(2, 1, False)

    def invoke(self, payload):
        return {"answer": payload["arguments"]["value"]}


def test_langchain_and_langgraph_adapters_use_invoke_contract():
    decision = Decision("implement", {"value": "ok"}, "verified")
    assert LangChainRunnableProvider(Runnable()).implement(decision) == {"answer": "ok"}
    assert LangGraphProvider(Runnable()).implement(decision) == {"answer": "ok"}


def test_verified_provider_rejects_model_schema_drift():
    verifier = ResultVerifier({"answer": str})
    provider = VerifiedProvider(LangChainRunnableProvider(Runnable()), verifier)
    assert provider.implement(Decision("implement", {"value": "ok"}, "verified")) == {"answer": "ok"}
    assert provider.last_usage.as_dict() == {"input_tokens": 2, "output_tokens": 1, "estimated": False}
    with pytest.raises(ValueError):
        ResultVerifier({"answer": str}).verify({"answer": "ok", "unexpected": 1})
