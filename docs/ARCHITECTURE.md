# SoftwareWorkbench architecture

## Execution flow

```text
user prompt
    -> WorkSpecification
    -> RunManifest
    -> OPA/Rego or LangChain/LangGraph decision engine
    -> typed Decision
    -> tool or implementation provider
    -> validated effect
    -> append-only EventLog
    -> event bus / CloudEvent / replay / learning dataset
```

## Ownership

- `specification.py` owns prompt normalization.
- `controls.py` owns token budgets, context selection, tools, and run identity.
- `rego.py` owns deterministic policy decisions.
- `adapters.py` owns LangChain and LangGraph boundaries.
- `openai.py`, `anthropic.py`, and `qwen.py` own model implementation boundaries.
- `runtime.py` and `async_runtime.py` own execution state transitions.
- `events.py` and `storage.py` own delivery, receipts, and replay.
- `tools.py` and `mcp.py` own controlled tool execution and MCP transport.
- `semantic.py` owns Pydantic, SHACL, SPARQL, SWRL, ODRL, and PROV-O integration.
- `learning.py` owns offline examples and approval-gated proposals.
- `healing.py` owns bounded known repair actions.

## Invariants

1. A decision engine selects an action. A provider implements the action.
2. A model output cannot mutate state until it passes validation.
3. A committed event is immutable, ordered, hashed, and correlated to one run.
4. A replay never calls a model or provider.
5. Learning creates a proposal. Approval is explicit.
6. Unknown repair actions stop safely.
7. Token budgets and tool permissions are explicit inputs.
8. Optional semantic engines fail explicitly when unavailable.
9. Built-in semantic operations use the same registered-tool authorization and
   event lifecycle as application tools.
10. Generated `run_id` values are unique per execution; callers supplying an
    explicit `run_id` are responsible for keeping it unique. `run_fingerprint`
    is stable for equivalent inputs and deployment controls.
11. Boundary failures carry stable error codes, retryability, and a suggested
    repair action without persisting exception text.
12. Non-retryable permission failures stop without repeating the same effect.

## Deployment profiles

- **Core**: standard library, fixture Rego engine, in-memory events.
- **Local durable**: OPA CLI, JSONL events, JSONL receipts, local Qwen3 endpoint.
- **Service**: OPA HTTP, Streamable HTTP MCP, CloudEvents, durable consumer receipts.
- **Semantic**: Pydantic, RDFLib, pySHACL, configured SWRL and ODRL engines.
- **Learning**: DSPy optimizer, offline dataset, metric and evidence approval gates.

## Performance controls

The synchronous and asynchronous runtimes share the same event contract. Durable
JSONL logging is conservative by default: every append is flushed and synced.
Higher-throughput deployments may use `sync_every` batching; every append is still
flushed, while `fsync` occurs after each N appends on that log instance. Provider,
decision-engine, and durable-log work in the async runtime is kept off the event
loop when the integration is synchronous.

## Feedback contract

Failed decisions and effects include a stable `error_code`, a `retryable` flag, and
`suggested_repair`. Detailed exception messages are intentionally not included in
the agent-facing event payload. Validation and permission failures are separated
from transient transport failures so the runtime can stop, reduce context, retry,
or switch provider deliberately.

