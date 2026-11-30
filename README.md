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
See [`docs/SPECIFICATION.md`](docs/SPECIFICATION.md) for the ASD-STE100-style contract.

