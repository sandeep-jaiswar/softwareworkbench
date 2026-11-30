import pytest
import asyncio

from softwareworkbench.controls import TokenBudget
from softwareworkbench.providers import AsyncBudgetedProvider, BudgetedProvider, TokenBudgetExceeded
from softwareworkbench.runtime import Decision
from softwareworkbench.usage import Usage


class Provider:
    def __init__(self, result):
        self.result = result
        self.last_usage = Usage(3, 2, False)

    def implement(self, decision):
        return self.result


def test_budgeted_provider_accepts_result_within_budget():
    provider = BudgetedProvider(Provider({"answer": "ok"}), TokenBudget(100, 10))
    assert provider.implement(Decision("implement", {}, "facts")) == {"answer": "ok"}
    assert provider.last_usage.as_dict() == {"input_tokens": 3, "output_tokens": 2, "estimated": False}


def test_budgeted_provider_rejects_large_output():
    provider = BudgetedProvider(Provider({"answer": "x" * 100}), TokenBudget(100, 2))
    with pytest.raises(TokenBudgetExceeded, match="output"):
        provider.implement(Decision("implement", {}, "facts"))


def test_async_budgeted_provider_awaits_and_enforces_budget():
    class AsyncProvider:
        async def implement(self, decision):
            return {"answer": "ok"}

    provider = AsyncBudgetedProvider(AsyncProvider(), TokenBudget(100, 10))
    assert asyncio.run(provider.implement(Decision("implement", {}, "facts"))) == {"answer": "ok"}
