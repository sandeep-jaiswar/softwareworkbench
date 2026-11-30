import pytest

from softwareworkbench.specification import normalize_prompt


def test_prompt_normalization_is_controlled_and_reviewable():
    specification = normalize_prompt("  Build an invoice workflow.  ")
    assert specification.purpose == "Build an invoice workflow."
    assert specification.constraints
    assert "PURPOSE: Build an invoice workflow." in specification.render()
    assert "ACCEPTANCE:" in specification.render()


def test_empty_prompt_is_rejected():
    with pytest.raises(ValueError):
        normalize_prompt("  ")
