# SoftwareWorkbench

SoftwareWorkbench is a deterministic, event-driven runtime for agentic workflows.
It separates **decision** from **implementation**:

- OPA/Rego (the decision engine) selects the next typed action from explicit state.
- A provider (OpenAI, Anthropic, or a test double) implements that action.
- An append-only event log records every input, decision, effect, failure, and repair.

The kernel has no mandatory model dependency. LangChain and LangGraph adapters belong
at the edge, so replay and tests do not require a network or a model account.

## Quick start

```powershell
python -m pytest
```

The initial slice is intentionally small: typed events, canonical hashing, an
OPA/Rego policy, Qwen3 provider adapters, offline learning proposals, and bounded
self-healing.

Event delivery is at-least-once by design. Consumers use receipt-based idempotency,
and execution state can be rebuilt from the committed event stream without model
or provider calls.

Each run emits a deterministic manifest with its Rego policy version, model,
token budget, authorized tools, and stable run ID.

LangChain Runnables and compiled LangGraph graphs can be used as implementation
providers. A `ResultVerifier` can reject missing, unexpected, or incorrectly typed
fields before provider output changes execution state.

Tools use a controlled registry with deterministic `list_tools` and `call_tool`
operations. Each tool has an explicit schema and must pass the runtime allow-list
before execution.

Every workbench also registers the built-in semantic tools for Pydantic, SHACL,
SPARQL, SWRL, ODRL, and PROV-O. Add their stable names to `runtime.tools` to
authorize them through the same registry and MCP boundary.
Use `register_pydantic_model(name, model)` and `register_semantic_graph(name,
graph)` when serialized tool calls need stable references to local models or RDF
graphs.
OPA decisions can invoke an authorized registered tool with action `tool` and
arguments `{"name": "...", "arguments": {...}}`; the result becomes a fact only
after the tool lifecycle succeeds.

Application code can use `SoftwareWorkbench` to compose the provider, Rego engine,
event log, tools, MCP server, and replay support behind one framework API.
Use `SoftwareWorkbench.from_langchain()` or `.from_langgraph()` for first-class
decision composition with either ecosystem.
Use `SoftwareWorkbench.from_opa_http()` or `.from_opa_cli()` for first-class
OPA/Rego decision composition.
Use `connect_cloud_events()` to attach a CloudEvents 1.0 sink to the committed
event bus.
Pass `result_verifier=ResultVerifier(...)` to enforce the provider result contract
for the workbench and all declared fallback providers.
Pass `context_items=(...)` to `run()` or `run_async()` to select deterministic,
priority-ordered context under the configured input-token budget.
Pass `odrl_policies={...}` to bind ODRL authorization to registered tools.
Use `propose_learning_async()` and `approve_learning_async()` when learning
operations run inside an event loop.
Use `export_learning_dataset(path)` to write a durable, integrity-checked
versioned dataset for offline DSPy optimization.
The configuration factory accepts the same fallback, verification, and ODRL
controls as direct construction.
TOML deployments can declare policies under `[odrl.policies.<tool>]` and use
provider kinds `qwen3`, `vllm`, or `sglang`.
Set `runtime.max_attempts` to bound self-healing retries.

Use `normalize_prompt()` to turn an unstructured request into a reviewable work
specification before execution. The result includes deterministic review notes for
vague terms, overlong purposes, and multiple actions; the original purpose is not
silently rewritten.

```powershell
softwareworkbench capabilities
softwareworkbench specify "Build an invoice workflow."
# Equivalent module form:
python -m softwareworkbench capabilities
```

Runtime controls can be loaded from [`examples/softwareworkbench.toml`](examples/softwareworkbench.toml)
with `WorkbenchConfig.from_toml()` and `SoftwareWorkbench.from_config()`. The same
configuration can select a durable JSONL event log and an OPA HTTP or CLI policy
engine, and can construct a local Qwen3-compatible provider without hosted credentials.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for component ownership,
execution flow, invariants, and deployment profiles.

Repository CI runs the full test suite on Python 3.11, 3.12, and 3.13.
See [`docs/SPECIFICATION.md`](docs/SPECIFICATION.md) for the ASD-STE100-style contract.

