"""Tightly-bound semantic toolchain adapters.

The facade keeps the core dependency-light. Optional engines are loaded only when
their operation is used: Pydantic, pySHACL/RDFLib, SWRL, and ODRL implementations
can be supplied by the deployment without changing runtime contracts.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Callable, Mapping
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
    OPERATIONS = (
        "pydantic.validate", "shacl.validate", "sparql.query",
        "swrl.infer", "odrl.authorize", "prov-o.provenance",
    )

    def __init__(self, *, shacl: Callable[..., Any] | None = None,
                 swrl: Callable[..., Any] | None = None,
                 odrl: Callable[..., Any] | None = None,
                 models: Mapping[str, Any] | None = None,
                 graphs: Mapping[str, Any] | None = None) -> None:
        self._shacl = shacl
        self._swrl = swrl or apply_swrl
        self._odrl = odrl or odrl_authorize
        self._models = dict(models or {})
        self._graphs = dict(graphs or {})

    def register_model(self, name: str, model: Any) -> None:
        """Register a stable name for a Pydantic-compatible model."""
        if not isinstance(name, str) or not name or name in self._models:
            raise ValueError(f"invalid or duplicate semantic model: {name}")
        self._models[name] = model

    def _resolve_model(self, model: Any) -> Any:
        if isinstance(model, str):
            try:
                return self._models[model]
            except KeyError as exc:
                raise ValueError(f"unknown semantic model: {model}") from exc
        return model

    def register_graph(self, name: str, graph: Any) -> None:
        """Register a stable name for an RDF graph used by SHACL or SPARQL."""
        if not isinstance(name, str) or not name or name in self._graphs:
            raise ValueError(f"invalid or duplicate semantic graph: {name}")
        self._graphs[name] = graph

    def _resolve_graph(self, graph: Any) -> Any:
        if isinstance(graph, str):
            try:
                return self._graphs[graph]
            except KeyError as exc:
                raise ValueError(f"unknown semantic graph: {graph}") from exc
        return graph

    def operations(self) -> tuple[str, ...]:
        """Return the stable names of the built-in semantic operations."""
        return self.OPERATIONS

    def call(self, operation: str, arguments: dict[str, Any]) -> Any:
        """Dispatch one built-in semantic operation with explicit arguments."""
        if not isinstance(arguments, dict):
            raise TypeError("semantic tool arguments must be an object")
        handlers = {
            "pydantic.validate": lambda: self.pydantic(
                self._resolve_model(arguments["model"]), arguments["value"]),
            "shacl.validate": lambda: self.shacl_validate(
                self._resolve_graph(arguments["data_graph"]),
                self._resolve_graph(arguments["shapes_graph"]), **arguments.get("options", {})),
            "sparql.query": lambda: self.sparql(
                self._resolve_graph(arguments["graph"]), arguments["query"]),
            "swrl.infer": lambda: self.swrl_infer(
                self._resolve_graph(arguments["graph"]), arguments["rules"],
                max_rounds=arguments.get("max_rounds", 16)),
            "odrl.authorize": lambda: self.odrl_authorize(arguments["request"], arguments["policy"]),
            "prov-o.provenance": lambda: self.provenance(arguments["activity"], arguments["payload"]),
        }
        if operation not in handlers:
            raise ValueError(f"unknown semantic operation: {operation}")
        try:
            return handlers[operation]()
        except KeyError as exc:
            raise ValueError(f"missing semantic argument: {exc.args[0]}") from exc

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

    def swrl_infer(self, graph: Any, rules: Any, *, max_rounds: int = 16) -> Any:
        if self._swrl is apply_swrl:
            return self._swrl(graph, rules, max_rounds=max_rounds)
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

