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
    review: tuple[str, ...] = ()

    def render(self) -> str:
        lines = ["PURPOSE: " + self.purpose]
        for label, values in (("INPUT", self.inputs), ("OUTPUT", self.outputs),
                              ("CONSTRAINT", self.constraints), ("ACCEPTANCE", self.acceptance),
                              ("UNKNOWN", self.unknowns)):
            lines.extend(f"{label}: {value}" for value in values)
        lines.extend(f"REVIEW: {item}" for item in self.review)
        return "\n".join(lines)


_VAGUE_WORDS = frozenset({"etc", "stuff", "things", "appropriate", "quickly", "soon", "simple"})


def _review_purpose(purpose: str) -> tuple[str, ...]:
    """Return stable ASD-STE100-style review notes without changing user text."""
    words = re.findall(r"[A-Za-z]+", purpose)
    lowered = {word.lower() for word in words}
    notes: list[str] = []
    vague = sorted(lowered & _VAGUE_WORDS)
    if vague:
        notes.append("replace vague terms: " + ", ".join(vague))
    if len(words) > 25:
        notes.append("shorten the purpose to 25 words or fewer")
    if re.search(r"\b(and then|and also|then)\b", purpose, re.IGNORECASE):
        notes.append("split multiple actions into separate requirements")
    return tuple(notes)


def normalize_prompt(prompt: str) -> WorkSpecification:
    """Create a reviewable specification from optional controlled labels."""
    clean = re.sub(r"\s+", " ", prompt.strip())
    if not clean:
        raise ValueError("prompt must not be empty")
    labels = {"purpose": "purpose", "input": "inputs", "inputs": "inputs",
              "output": "outputs", "outputs": "outputs", "constraint": "constraints",
              "constraints": "constraints", "acceptance": "acceptance",
              "unknown": "unknowns", "unknowns": "unknowns"}
    fields: dict[str, list[str]] = {key: [] for key in {"purpose", "inputs", "outputs",
                                                        "constraints", "acceptance", "unknowns"}}
    unlabeled: list[str] = []
    for line in prompt.splitlines():
        match = re.match(r"^\s*([A-Za-z]+)\s*:\s*(.*?)\s*$", line)
        if match is None or match.group(1).lower() not in labels:
            if line.strip():
                unlabeled.append(re.sub(r"\s+", " ", line.strip()))
            continue
        value = re.sub(r"\s+", " ", match.group(2).strip())
        if value:
            fields[labels[match.group(1).lower()]].extend(
                part.strip() for part in re.split(r"\s*;\s*", value) if part.strip())
    purpose = fields["purpose"][0] if fields["purpose"] else (unlabeled[0] if unlabeled else clean)
    constraints = ("Use explicit inputs.", "Record decisions and outcomes.")
    acceptance = ("The requested result is produced.", "The execution can be inspected and replayed.")
    unknowns = ("The required inputs are not fully known.",)
    return WorkSpecification(purpose, tuple(fields["inputs"]), tuple(fields["outputs"]),
                             tuple(fields["constraints"]) or constraints,
                             tuple(fields["acceptance"]) or acceptance,
                             tuple(fields["unknowns"]) or unknowns,
                             _review_purpose(purpose))

