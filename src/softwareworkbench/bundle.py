"""Integrity checks for the Rego policy bundle used by a runtime."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path


class RegoBundle:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def digest(self) -> str:
        if self.path.is_file():
            return sha256(self.path.read_bytes()).hexdigest()
        if not self.path.is_dir():
            raise FileNotFoundError(self.path)
        digest = sha256()
        files = sorted((item for item in self.path.rglob("*") if item.is_file()),
                       key=lambda item: item.relative_to(self.path).as_posix())
        for item in files:
            relative = item.relative_to(self.path).as_posix().encode("utf-8")
            content = item.read_bytes()
            digest.update(len(relative).to_bytes(8, "big"))
            digest.update(relative)
            digest.update(len(content).to_bytes(8, "big"))
            digest.update(content)
        return digest.hexdigest()

    def verify(self, expected_digest: str) -> None:
        if self.digest() != expected_digest:
            raise ValueError("Rego policy bundle integrity check failed")
