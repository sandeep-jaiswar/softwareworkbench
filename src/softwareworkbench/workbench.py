"""High-level composition API for SoftwareWorkbench applications."""

from __future__ import annotations

import asyncio
import inspect
import os
from contextvars import ContextVar
from typing import Any

from .controls import ContextItem, ContextSelector, RunManifest, TokenBudget, ToolPolicy
from .events import (AsyncEventReplayDispatcher, AsyncInMemoryEventBus,
                     ExecutionReplayer, EventReplayDispatcher)
from .mcp import McpServer
from .runtime import AgentRuntime, DecisionEngine, Event, EventLog, ImplementationProvider
from .storage import JsonlEventLog
from .rego import (AsyncOpaCliDecisionEngine, AsyncOpaHttpDecisionEngine,
                   OpaCliDecisionEngine, OpaHttpDecisionEngine)
from .qwen import Qwen3Provider, SglangQwen3Provider, VllmQwen3Provider
from .openai import OpenAIProvider
from .anthropic import AnthropicProvider
from .tools import ToolRegistry, ToolSpec
from .inspection import RunInspector
from .learning import DspyOfflineLearner, LearningDataset
from .cloudevents import CloudEventPublisher
from .verification import AsyncVerifiedProvider, ResultVerifier, VerifiedProvider
from .healing import SelfHealer
from .specification import normalize_prompt
from .semantic import SemanticToolchain
from .capabilities import available as available_capabilities
from .config import WorkbenchConfig
from .async_runtime import AsyncAgentRuntime
from .health import HealthReport, check as health_check


class SoftwareWorkbench:
    """Compose policy, provider, events, tools, and replay into one application API."""

    def __init__(self, provider: ImplementationProvider, *, engine: DecisionEngine | None = None,
                 log: EventLog | None = None, model_name: str | None = None,
                 policy_version: str = "rego-v1", token_budget: TokenBudget | None = None,
                 allowed_tools: tuple[str, ...] = (), semantic: SemanticToolchain | None = None,
                 enforce_policy_version: bool = False, fallback_providers: tuple[Any, ...] = (),
                 include_semantic_tools: bool = True,
                 result_verifier: ResultVerifier | None = None,
                 odrl_policies: dict[str, Any] | None = None,
                 max_attempts: int = 3, profiler: Any | None = None,
                 profiler_config: Any | None = None) -> None:
        self.provider = provider
        self.engine = engine
        self.log = log or EventLog()
        self.bus = AsyncInMemoryEventBus()
        self.model_name = model_name
        self.policy_version = policy_version
        self.token_budget = token_budget
        self.allowed_tools = allowed_tools
        self.enforce_policy_version = enforce_policy_version
        self.fallback_providers = tuple(fallback_providers)
        self.result_verifier = result_verifier
        # Profiling is an optional composition concern.  Keep the object and its
        # configuration on the high-level API so profiler implementations can be
        # attached without making the core runtime depend on one.
        self.profiler = profiler
        self.profiler_config = profiler_config
        self.max_attempts = SelfHealer(max_attempts).max_attempts
        self.semantic = semantic or SemanticToolchain()
        self._run_context: ContextVar[str | None] = ContextVar(
            "softwareworkbench_run_id", default=None
        )
        self._last_run_id: str | None = None
        self.tools = ToolRegistry(ToolPolicy(allowed_tools), semantic=self.semantic,
                                  odrl_policies=odrl_policies,
                                  event_sink=self._record_tool_event)
        if include_semantic_tools:
            self._register_semantic_tools()

    @classmethod
    def from_langchain(cls, provider: ImplementationProvider, runnable: Any, **kwargs: Any) -> "SoftwareWorkbench":
        """Compose a workbench with a LangChain Runnable decision boundary."""
        from .adapters import LangChainDecisionEngine
        return cls(provider, engine=LangChainDecisionEngine(runnable), **kwargs)

    @classmethod
    def from_langgraph(cls, provider: ImplementationProvider, graph: Any, **kwargs: Any) -> "SoftwareWorkbench":
        """Compose a workbench with a compiled LangGraph decision boundary."""
        from .adapters import LangGraphDecisionEngine
        return cls(provider, engine=LangGraphDecisionEngine(graph), **kwargs)

    @classmethod
    def from_opa_http(cls, provider: ImplementationProvider, endpoint: str,
                      policy_path: str = "softwareworkbench/decision", **kwargs: Any) -> "SoftwareWorkbench":
        """Compose a workbench with an OPA HTTP decision authority."""
        transport = kwargs.pop("transport", None)
        return cls(provider, engine=OpaHttpDecisionEngine(
            endpoint, policy_path, transport=transport,
            max_attempts=kwargs.get("max_attempts", 3)), **kwargs)

    @classmethod
    def from_opa_cli(cls, provider: ImplementationProvider, policy_file: str,
                     query: str = "data.softwareworkbench.decision.decision", **kwargs: Any) -> "SoftwareWorkbench":
        """Compose a workbench with an OPA CLI decision authority."""
        engine_options = {key: kwargs.pop(key) for key in ("binary", "runner", "expected_digest")
                          if key in kwargs}
        engine_options["max_attempts"] = kwargs.get("max_attempts", 3)
        return cls(provider, engine=OpaCliDecisionEngine(policy_file, query, **engine_options), **kwargs)

    @classmethod
    def from_decision_model(cls, provider: ImplementationProvider, command: Any, **kwargs: Any) -> "SoftwareWorkbench":
        """Compose a workbench with the opt-in Rust decision-model bridge."""
        from .decision_model import DecisionModelEngine
        return cls(provider, engine=DecisionModelEngine(command), **kwargs)

    def _register_semantic_tools(self) -> None:
        """Expose the built-in semantic operations through the normal tool boundary."""
        schemas = {
            "pydantic.validate": ({"model", "value"}, {"model": {}, "value": {}}),
            "shacl.validate": ({"data_graph", "shapes_graph"},
                                {"data_graph": {}, "shapes_graph": {}, "options": {}}),
            "sparql.query": ({"graph", "query"}, {"graph": {}, "query": {"type": "string"}}),
            "swrl.infer": ({"graph", "rules"}, {
                "graph": {}, "rules": {}, "max_rounds": {"type": "integer",
                                                               "minimum": 1},
            }),
            "odrl.authorize": ({"request", "policy"}, {"request": {}, "policy": {}}),
            "prov-o.provenance": ({"activity", "payload"},
                                   {"activity": {"type": "string"}, "payload": {}}),
        }
        for name in self.semantic.operations():
            required, properties = schemas[name]
            self.tools.register(ToolSpec(
                name, f"Built-in {name} semantic operation.",
                {"type": "object", "properties": properties,
                 "required": sorted(required)},
                lambda arguments, operation=name: self._semantic_tool_output(
                    self.semantic.call(operation, arguments)),
            ))

    @staticmethod
    def _semantic_tool_output(result: Any) -> Any:
        """Keep registered-tool results canonical without changing direct APIs."""
        if result is None or isinstance(result, (str, int, float, bool)):
            return result
        if isinstance(result, dict):
            return {str(key): SoftwareWorkbench._semantic_tool_output(value)
                    for key, value in sorted(result.items(), key=lambda item: str(item[0]))}
        if isinstance(result, (list, tuple)):
            return [SoftwareWorkbench._semantic_tool_output(value) for value in result]
        if hasattr(result, "prov_o") and hasattr(result, "activity"):
            return {"activity": result.activity, "entity": result.entity,
                    "generated_by": result.generated_by, "prov_o": result.prov_o()}
        if hasattr(result, "model_dump"):
            return result.model_dump(mode="json")
        serializer = getattr(result, "serialize", None)
        if callable(serializer):
            try:
                serialized = serializer(format="json")
            except (TypeError, ValueError):
                serialized = serializer()
            return serialized.decode() if isinstance(serialized, bytes) else str(serialized)
        if hasattr(result, "__dataclass_fields__"):
            from dataclasses import asdict
            return SoftwareWorkbench._semantic_tool_output(asdict(result))
        return result

    def _record_tool_event(self, event: Any) -> None:
        run_id = self._run_context.get() or self._last_run_id
        if run_id is not None and "run_id" not in event.payload:
            event = type(event)(event.kind, {**event.payload, "run_id": run_id})
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            committed = self.log.append(event)
            self.bus.publish(committed)
            return None

        async def commit() -> None:
            committed = await asyncio.to_thread(self.log.append, event)
            await self.bus.publish_async(committed)

        return commit()

    def _record_tool_event_sync(self, event: Event) -> None:
        """Record from a synchronous facade even when a loop is already active."""
        result = self._record_tool_event(event)
        if inspect.isawaitable(result):
            try:
                asyncio.get_running_loop().create_task(result)
            except RuntimeError:
                result.close()

    def _record_learning_event(self, event: Event) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            committed = self.log.append(event)
            self.bus.publish(committed)
            return
        loop.create_task(self._record_learning_event_async(event))

    async def _record_learning_event_async(self, event: Event) -> None:
        committed = await asyncio.to_thread(self.log.append, event)
        await self.bus.publish_async(committed)

    @classmethod
    def from_config(cls, provider: ImplementationProvider | None, config: WorkbenchConfig,
                    *, engine: DecisionEngine | None = None, log: EventLog | None = None,
                    semantic: SemanticToolchain | None = None,
                    fallback_providers: tuple[Any, ...] = (),
                    result_verifier: ResultVerifier | None = None,
                    odrl_policies: dict[str, Any] | None = None,
                    profiler: Any | None = None,
                    profiler_config: Any | None = None) -> "SoftwareWorkbench":
        configured_provider = provider
        if configured_provider is None:
            kind = config.provider_kind
            if kind in {"qwen3", "vllm", "sglang", "vllm-qwen3", "sglang-qwen3"}:
                if not config.provider_base_url:
                    raise ValueError(f"{kind} provider requires provider.base_url")
                provider_types = {
                    "qwen3": Qwen3Provider,
                    "vllm": VllmQwen3Provider,
                    "sglang": SglangQwen3Provider,
                    "vllm-qwen3": VllmQwen3Provider,
                    "sglang-qwen3": SglangQwen3Provider,
                }
                configured_provider = provider_types[kind](config.provider_base_url, config.model,
                                                           budget=config.token_budget)
            elif kind in {"openai", "anthropic"}:
                if not config.provider_api_key_env:
                    raise ValueError(f"{kind} provider requires provider.api_key_env")
                api_key = os.environ.get(config.provider_api_key_env)
                if not api_key:
                    raise ValueError(f"environment variable is not set: {config.provider_api_key_env}")
                provider_type = OpenAIProvider if kind == "openai" else AnthropicProvider
                kwargs = {"api_key": api_key, "model": config.model, "budget": config.token_budget}
                if config.provider_base_url:
                    kwargs["base_url"] = config.provider_base_url
                configured_provider = provider_type(**kwargs)
            elif kind != "custom":
                raise ValueError(f"unknown provider: {kind}")
            else:
                raise ValueError("provider is required when provider.kind is custom")
        configured_log = log
        if configured_log is None and config.event_log is not None:
            configured_log = JsonlEventLog(config.event_log)
        configured_engine = engine
        if configured_engine is None and config.policy_engine == "opa-http":
            if not config.opa_endpoint:
                raise ValueError("opa-http policy engine requires policy.endpoint")
            configured_engine = OpaHttpDecisionEngine(
                config.opa_endpoint, config.opa_policy_path, max_attempts=config.max_attempts)
        elif configured_engine is None and config.policy_engine == "opa-cli":
            if not config.opa_policy_file:
                raise ValueError("opa-cli policy engine requires policy.file")
            configured_engine = OpaCliDecisionEngine(
                config.opa_policy_file, config.opa_query, binary=config.opa_binary,
                expected_digest=config.opa_expected_digest, max_attempts=config.max_attempts)
        elif configured_engine is None and config.policy_engine != "fixture":
            raise ValueError(f"unknown policy engine: {config.policy_engine}")
        return cls(configured_provider, engine=configured_engine, log=configured_log, model_name=config.model,
                   policy_version=config.policy_version, token_budget=config.token_budget,
                   allowed_tools=config.tools, semantic=semantic,
                   enforce_policy_version=config.enforce_policy_version,
                   fallback_providers=fallback_providers,
                   result_verifier=result_verifier,
                   odrl_policies=(config.odrl_policies if odrl_policies is None else odrl_policies),
                   max_attempts=config.max_attempts, profiler=profiler,
                   profiler_config=profiler_config)

    def register_tool(self, spec: ToolSpec) -> "SoftwareWorkbench":
        self.tools.register(spec)
        return self

    def health(self) -> HealthReport:
        """Return a fast, side-effect-free process health report."""
        return health_check(self)

    def readiness(self) -> HealthReport:
        """Return the report used by a load balancer before sending traffic."""
        return self.health()

    def register_pydantic_model(self, name: str, model: Any) -> "SoftwareWorkbench":
        """Register a stable model name for the built-in Pydantic tool."""
        self.semantic.register_model(name, model)
        return self

    def register_semantic_graph(self, name: str, graph: Any) -> "SoftwareWorkbench":
        """Register a stable RDF graph name for built-in SHACL and SPARQL tools."""
        self.semantic.register_graph(name, graph)
        return self

    def run(self, goal: str, *, initial_facts: dict[str, Any] | None = None,
            context_items: Any | None = None):
        facts = dict(initial_facts or {})
        budget = self.token_budget or TokenBudget(4096, 1024)
        if context_items is not None:
            facts["context"] = self._selected_context(context_items, budget)
        run_id = RunManifest.create(
            goal, policy_version=self.policy_version,
            model=self.model_name or type(self.provider).__name__, budget=budget,
            tools=self.allowed_tools, inputs=facts, max_attempts=self.max_attempts).run_id
        self._last_run_id = run_id
        token = self._run_context.set(run_id)
        provider = self.provider
        fallbacks = self.fallback_providers
        if self.result_verifier is not None:
            provider = VerifiedProvider(provider, self.result_verifier)
            fallbacks = tuple(VerifiedProvider(item, self.result_verifier) for item in fallbacks)
        runtime = AgentRuntime(provider, engine=self.engine, log=self.log, bus=self.bus,
                               model_name=self.model_name or type(self.provider).__name__,
                               policy_version=self.policy_version,
                               token_budget=self.token_budget, tools=self.allowed_tools,
                               enforce_policy_version=self.enforce_policy_version,
                               fallback_providers=fallbacks,
                               healer=SelfHealer(self.max_attempts),
                               tool_executor=self.tools.call_tool,
                               profiler=self.profiler)
        try:
            return runtime.run(goal, initial_facts=facts, run_id=run_id)
        finally:
            self._run_context.reset(token)

    @staticmethod
    def _selected_context(items: Any, budget: TokenBudget) -> list[dict[str, Any]]:
        if items is None:
            return []
        selected = ContextSelector().select(tuple(items), budget)
        return [{"key": item.key, "text": item.text, "priority": item.priority} for item in selected]

    def select_context(self, items: Any) -> tuple[ContextItem, ...]:
        """Select context deterministically under the configured input budget."""
        budget = self.token_budget or TokenBudget(4096, 1024)
        return ContextSelector().select(tuple(items), budget)

    def run_prompt(self, prompt: str, *, initial_facts: dict[str, Any] | None = None,
                   context_items: Any | None = None):
        specification = normalize_prompt(prompt)
        facts = dict(initial_facts or {})
        facts["work_specification"] = specification.render()
        return self.run(specification.purpose, initial_facts=facts, context_items=context_items)

    async def run_async(self, goal: str, *, initial_facts: dict[str, Any] | None = None,
                        context_items: Any | None = None):
        facts = dict(initial_facts or {})
        budget = self.token_budget or TokenBudget(4096, 1024)
        if context_items is not None:
            facts["context"] = self._selected_context(context_items, budget)
        run_id = RunManifest.create(
            goal, policy_version=self.policy_version,
            model=self.model_name or type(self.provider).__name__, budget=budget,
            tools=self.allowed_tools, inputs=facts, max_attempts=self.max_attempts).run_id
        self._last_run_id = run_id
        token = self._run_context.set(run_id)
        async_engine = self.engine
        if isinstance(self.engine, OpaHttpDecisionEngine):
            async_engine = AsyncOpaHttpDecisionEngine(
                self.engine.endpoint, self.engine.policy_path, transport=self.engine.transport,
                max_attempts=self.engine.max_attempts)
        elif isinstance(self.engine, OpaCliDecisionEngine):
            async_engine = AsyncOpaCliDecisionEngine(
                self.engine.policy_file, self.engine.query, binary=self.engine.binary,
                runner=self.engine.runner, expected_digest=self.engine.expected_digest,
                max_attempts=self.engine.max_attempts)
        else:
            from .adapters import (AsyncLangChainDecisionEngine, AsyncLangGraphDecisionEngine,
                                   LangChainDecisionEngine, LangGraphDecisionEngine)
            if isinstance(self.engine, LangChainDecisionEngine):
                async_engine = AsyncLangChainDecisionEngine(self.engine.runnable)
            elif isinstance(self.engine, LangGraphDecisionEngine):
                async_engine = AsyncLangGraphDecisionEngine(self.engine.graph)
        provider = self.provider
        fallbacks = self.fallback_providers
        if self.result_verifier is not None:
            provider = AsyncVerifiedProvider(provider, self.result_verifier)
            fallbacks = tuple(AsyncVerifiedProvider(item, self.result_verifier) for item in fallbacks)
        runtime = AsyncAgentRuntime(provider, engine=async_engine, log=self.log, bus=self.bus,
                                    model_name=self.model_name or type(self.provider).__name__,
                                    policy_version=self.policy_version,
                                    token_budget=self.token_budget,
                                    enforce_policy_version=self.enforce_policy_version,
                                    tools=self.allowed_tools,
                                    fallback_providers=fallbacks,
                                    healer=SelfHealer(self.max_attempts),
                                    tool_executor=self.tools.call_tool_async,
                                    profiler=self.profiler)
        try:
            return await runtime.run(goal, initial_facts=facts, run_id=run_id)
        finally:
            self._run_context.reset(token)

    def mcp_server(self) -> McpServer:
        return McpServer(self.tools)

    def call_tool(self, name: str, arguments: dict[str, Any]):
        return self.tools.call_tool(name, arguments)

    async def call_tool_async(self, name: str, arguments: dict[str, Any]):
        return await self.tools.call_tool_async(name, arguments)

    def replay(self, *, run_id: str | None = None):
        return ExecutionReplayer().replay(self.log.all(), run_id=run_id)

    def replay_events(self) -> int:
        return EventReplayDispatcher(self.bus).dispatch(self.log.all())

    async def replay_events_async(self) -> int:
        return await AsyncEventReplayDispatcher(self.bus).dispatch(self.log.all())

    def connect_cloud_events(self, sink: Any, *, source: str = "softwareworkbench") -> CloudEventPublisher:
        """Publish every committed bus event as a CloudEvents 1.0 document."""
        publisher = CloudEventPublisher(sink, source=source)
        self.bus.subscribe(publisher.publish)
        return publisher

    def inspect(self, *, run_id: str | None = None):
        return RunInspector().inspect(self.log.all(), run_id=run_id)

    def learning_dataset(self) -> LearningDataset:
        return LearningDataset.from_events(self.log.all())

    def export_learning_dataset(self, path: str) -> LearningDataset:
        """Persist the current committed history as a versioned offline dataset."""
        dataset = self.learning_dataset()
        dataset.write(path)
        return dataset

    def _build_learning_proposal(self, optimizer: Any, program: Any, evaluator: Any,
                                 evidence: tuple[Any, ...]) -> Any:
        dataset = self.learning_dataset()
        source_evidence = list(evidence) + [{"event_id": event_id} for event_id in dataset.source_event_ids]
        return DspyOfflineLearner(optimizer, evaluator=evaluator).propose(
            program, dataset, source_policy=self.policy_version, evidence=source_evidence)

    def propose_learning(self, optimizer: Any, program: Any, evaluator: Any,
                         *, evidence: tuple[Any, ...] = (), store: Any | None = None):
        """Create an approval-gated DSPy proposal from committed run history."""
        proposal = self._build_learning_proposal(optimizer, program, evaluator, evidence)
        if store is not None:
            store.put(proposal)
        self._record_learning_event(Event("learning.proposed", proposal.record()))
        return proposal

    def approve_learning(self, store: Any, proposal_id: str, *,
                         minimum_metric: float | None = None,
                         require_evidence: bool = False):
        approved = store.approve(proposal_id, minimum_metric=minimum_metric,
                                 require_evidence=require_evidence)
        self._record_learning_event(Event("learning.approved", approved.record()))
        return approved

    async def propose_learning_async(self, optimizer: Any, program: Any, evaluator: Any,
                                     *, evidence: tuple[Any, ...] = (), store: Any | None = None):
        """Create and durably publish a DSPy proposal without blocking the event loop."""
        proposal = await asyncio.to_thread(
            self._build_learning_proposal, optimizer, program, evaluator, evidence)
        if store is not None:
            await asyncio.to_thread(store.put, proposal)
        await self._record_learning_event_async(Event("learning.proposed", proposal.record()))
        return proposal

    async def approve_learning_async(self, store: Any, proposal_id: str, *,
                                     minimum_metric: float | None = None,
                                     require_evidence: bool = False):
        """Approve and durably publish a DSPy proposal without blocking the event loop."""
        approved = await asyncio.to_thread(
            store.approve, proposal_id, minimum_metric=minimum_metric,
            require_evidence=require_evidence)
        await self._record_learning_event_async(Event("learning.approved", approved.record()))
        return approved

    def validate(self, model: Any, value: Any) -> Any:
        return self.semantic.pydantic(model, value)

    def validate_shacl(self, data_graph: Any, shapes_graph: Any, **options: Any) -> Any:
        return self.semantic.shacl_validate(data_graph, shapes_graph, **options)

    def query(self, graph: Any, sparql: str) -> Any:
        return self.semantic.sparql(graph, sparql)

    def infer(self, graph: Any, rules: Any) -> Any:
        return self.semantic.swrl_infer(graph, rules)

    def authorize(self, request: Any, policy: Any) -> bool:
        return self.semantic.odrl_authorize(request, policy)

    def provenance(self, activity: str, payload: Any):
        return self.semantic.provenance(activity, payload)

    def semantic_tools(self) -> tuple[str, ...]:
        """List the deterministic built-in semantic tool operations."""
        return self.semantic.operations()

    def call_semantic_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Run one built-in semantic operation through the workbench boundary."""
        self._record_tool_event_sync(Event("tool.called", {"name": name, "semantic": True}))
        try:
            if name in self.semantic.operations():
                self.tools.validate_arguments(name, arguments)
                self.tools.authorize(name, arguments)
            result = self.semantic.call(name, arguments)
            details = {"name": name, "semantic": True, "result_type": type(result).__name__}
            if name == "prov-o.provenance":
                details["provenance"] = self._semantic_tool_output(result)
            self._record_tool_event_sync(Event("tool.succeeded", {
                **details,
            }))
            return result
        except Exception as exc:
            self._record_tool_event_sync(Event("tool.failed", {
                "name": name, "semantic": True, "error": type(exc).__name__,
            }))
            raise

    async def call_semantic_tool_async(self, name: str, arguments: dict[str, Any]) -> Any:
        """Run a semantic operation and await its lifecycle consumers."""
        async def emit(event: Event) -> None:
            result = self._record_tool_event(event)
            if inspect.isawaitable(result):
                await result

        await emit(Event("tool.called", {"name": name, "semantic": True}))
        try:
            if name in self.semantic.operations():
                self.tools.validate_arguments(name, arguments)
                await self.tools.authorize_async(name, arguments)
            result = await asyncio.to_thread(self.semantic.call, name, arguments)
            details = {"name": name, "semantic": True, "result_type": type(result).__name__}
            if name == "prov-o.provenance":
                details["provenance"] = self._semantic_tool_output(result)
            await emit(Event("tool.succeeded", {**details}))
            return result
        except Exception as exc:
            await emit(Event("tool.failed", {
                "name": name, "semantic": True, "error": type(exc).__name__,
            }))
            raise

    def capabilities(self) -> dict[str, bool]:
        return available_capabilities()

