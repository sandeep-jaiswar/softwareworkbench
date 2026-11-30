import pytest

from softwareworkbench.controls import TokenBudget
from softwareworkbench.providers import BudgetedProvider, TokenBudgetExceeded
from softwareworkbench.runtime import Decision


class Provider:
    def __init__(self, result):
        self.result = result

    def implement(self, decision):
        return self.result


def test_budgeted_provider_accepts_result_within_budget():
    provider = BudgetedProvider(Provider({"answer": "ok"}), TokenBudget(100, 10))
    assert provider.implement(Decision("implement", {}, "facts")) == {"answer": "ok"}


def test_budgeted_provider_rejects_large_output():
    provider = BudgetedProvider(Provider({"answer": "x" * 100}), TokenBudget(100, 2))
    with pytest.raises(TokenBudgetExceeded, match="output"):
        provider.implement(Decision("implement", {}, "facts"))
