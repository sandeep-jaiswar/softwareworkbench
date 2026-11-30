import pytest

from softwareworkbench.providers import AllProvidersFailed, FailoverProvider
from softwareworkbench.runtime import Decision


class Broken:
    def implement(self, decision):
        raise TimeoutError()


class Working:
    def implement(self, decision):
        return {"answer": decision.arguments["value"]}


def test_failover_uses_declared_provider_order():
    result = FailoverProvider([Broken(), Working()]).implement(Decision("implement", {"value": "ok"}, "facts"))
    assert result == {"answer": "ok"}


def test_failover_reports_all_provider_errors():
    with pytest.raises(AllProvidersFailed) as raised:
        FailoverProvider([Broken(), Broken()]).implement(Decision("implement", {}, "facts"))
    assert raised.value.errors == ("TimeoutError", "TimeoutError")
