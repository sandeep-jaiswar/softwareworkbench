import pytest
import asyncio

from softwareworkbench.providers import AllProvidersFailed, AsyncFailoverProvider, FailoverProvider
from softwareworkbench.runtime import Decision
from softwareworkbench.usage import Usage


class Broken:
    def implement(self, decision):
        raise TimeoutError()


class Working:
    last_usage = Usage(3, 2, False)

    def implement(self, decision):
        return {"answer": decision.arguments["value"]}


def test_failover_uses_declared_provider_order():
    provider = FailoverProvider([Broken(), Working()])
    result = provider.implement(Decision("implement", {"value": "ok"}, "facts"))
    assert result == {"answer": "ok"}
    assert provider.last_usage.as_dict() == {"input_tokens": 3, "output_tokens": 2, "estimated": False}


def test_failover_reports_all_provider_errors():
    with pytest.raises(AllProvidersFailed) as raised:
        FailoverProvider([Broken(), Broken()]).implement(Decision("implement", {}, "facts"))
    assert raised.value.errors == ("TimeoutError", "TimeoutError")


def test_async_failover_awaits_in_declared_order():
    class AsyncBroken:
        async def implement(self, decision):
            raise TimeoutError()

    class AsyncWorking:
        async def implement(self, decision):
            return {"answer": "ok"}

    result = asyncio.run(AsyncFailoverProvider([AsyncBroken(), AsyncWorking()]).implement(
        Decision("implement", {}, "facts")))
    assert result == {"answer": "ok"}
