"""Tightly-bound semantic toolchain adapters.

The facade keeps the core dependency-light. Optional engines are loaded only when
their operation is used: Pydantic, pySHACL/RDFLib, SWRL, and ODRL implementations
can be supplied by the deployment without changing runtime contracts.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Callable
import json
from .semantic_logic import apply_swrl, odrl_authorize


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class ProvenanceRecord:
    activity: str
    entity: str
    generated_by: str

    def prov_o(self) -> tuple[tuple[str, str, str], ...]:
        return (
            (self.activity, "rdf:type", "prov:Activity"),
            (self.entity, "rdf:type", "prov:Entity"),
            (self.entity, "prov:wasGeneratedBy", self.activity),
        )


class SemanticToolchain:
    def __init__(self, *, shacl: Callable[..., Any] | None = None,
                 swrl: Callable[..., Any] | None = None,
                 odrl: Callable[..., Any] | None = None) -> None:
        self._shacl = shacl
        self._swrl = swrl or apply_swrl
        self._odrl = odrl or odrl_authorize

    @staticmethod
    def pydantic(model: Any, value: Any) -> Any:
        validator = getattr(model, "model_validate", None)
        if validator is None:
            validator = getattr(model, "parse_obj", None)
        if validator is None:
            raise TypeError("model must provide Pydantic model_validate or parse_obj")
        return validator(value)

    def shacl_validate(self, data_graph: Any, shapes_graph: Any, **options: Any) -> Any:
        validator = self._shacl
        if validator is None:
            try:
                from pyshacl import validate
            except ImportError as exc:
                raise RuntimeError("SHACL requires the optional pyshacl dependency") from exc
            validator = validate
        return validator(data_graph, shacl_graph=shapes_graph, **options)

    @staticmethod
    def sparql(graph: Any, query: str) -> Any:
        query_method = getattr(graph, "query", None)
        if query_method is None:
            raise TypeError("graph must provide the RDFLib query method")
        return query_method(query)

    def swrl_infer(self, graph: Any, rules: Any) -> Any:
        return self._swrl(graph, rules)

    def odrl_authorize(self, request: Any, policy: Any) -> bool:
        result = self._odrl(request, policy)
        if not isinstance(result, bool):
            raise TypeError("ODRL policy engine must return bool")
        return result

    @staticmethod
    def provenance(activity: str, payload: Any) -> ProvenanceRecord:
        entity = "urn:sw:entity:" + sha256(_canonical(payload).encode()).hexdigest()
        return ProvenanceRecord(activity, entity, activity)

