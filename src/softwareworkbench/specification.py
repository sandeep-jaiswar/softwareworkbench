"""Deterministic user-request normalization into a controlled specification."""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class WorkSpecification:
    purpose: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    constraints: tuple[str, ...]
    acceptance: tuple[str, ...]
    unknowns: tuple[str, ...]

    def render(self) -> str:
        lines = ["PURPOSE: " + self.purpose]
        for label, values in (("INPUT", self.inputs), ("OUTPUT", self.outputs),
                              ("CONSTRAINT", self.constraints), ("ACCEPTANCE", self.acceptance),
                              ("UNKNOWN", self.unknowns)):
            lines.extend(f"{label}: {value}" for value in values)
        return "\n".join(lines)


def normalize_prompt(prompt: str) -> WorkSpecification:
    """Create a reviewable first specification without pretending to infer facts."""
    clean = re.sub(r"\s+", " ", prompt.strip())
    if not clean:
        raise ValueError("prompt must not be empty")
    constraints = ("Use explicit inputs.", "Record decisions and outcomes.")
    acceptance = ("The requested result is produced.", "The execution can be inspected and replayed.")
    unknowns = ("The required inputs are not fully known.",)
    return WorkSpecification(clean, (), (), constraints, acceptance, unknowns)

