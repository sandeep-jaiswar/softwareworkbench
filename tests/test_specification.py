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


def test_normalize_prompt_extracts_controlled_labels():
    specification = normalize_prompt("""PURPOSE: Build an invoice workflow
INPUTS: orders; customer profile
OUTPUT: invoice
CONSTRAINTS: no network
ACCEPTANCE: total is correct
UNKNOWN: tax jurisdiction""")
    assert specification.purpose == "Build an invoice workflow"
    assert specification.inputs == ("orders", "customer profile")
    assert specification.outputs == ("invoice",)
    assert specification.constraints == ("no network",)
    assert specification.acceptance == ("total is correct",)
    assert specification.unknowns == ("tax jurisdiction",)


def test_normalization_reports_deterministic_controlled_language_review():
    specification = normalize_prompt("Build simple invoice stuff and then send it quickly.")
    assert specification.review == (
        "replace vague terms: quickly, simple, stuff",
        "split multiple actions into separate requirements",
    )
    assert "REVIEW: replace vague terms" in specification.render()
