"""Integrity checks for the Rego policy bundle used by a runtime."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path


class RegoBundle:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def digest(self) -> str:
        return sha256(self.path.read_bytes()).hexdigest()

    def verify(self, expected_digest: str) -> None:
        if self.digest() != expected_digest:
            raise ValueError("Rego policy bundle integrity check failed")
