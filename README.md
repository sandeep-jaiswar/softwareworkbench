# SoftwareWorkbench

SoftwareWorkbench is a deterministic, event-driven runtime for agentic workflows.
It separates **decision** from **implementation**:

- OPA/Rego (the decision engine) selects the next typed action from explicit state.
- A provider (OpenAI, Anthropic, or a test double) implements that action.
- An append-only event log records every input, decision, effect, failure, and repair.

## In simple terms

SoftwareWorkbench is a safety and reliability layer for AI agents.

An AI agent is a program that can make decisions and perform tasks. For example, an
agent might read an invoice, check its fields, calculate the total, and approve it
or send it for human review. SoftwareWorkbench helps keep this process controlled,
visible, and easy to understand.

It is a developer framework, not a ready-made end-user application. Developers use
it to build AI workflows that need more trust and control than a normal chatbot.

## Why this project exists

AI agents are useful, but they can also make different decisions each time, call the
wrong tool, return incorrect data, fail halfway through a task, or make it difficult
to understand what happened. These problems matter when an agent handles invoices,
payments, customer records, business operations, or other important work.

SoftwareWorkbench gives the agent clear boundaries. A policy selects the next action,
an approved provider or tool performs that action, and the result is checked before
it changes the workflow.

## How it works

The framework separates two responsibilities:

1. **Decision:** A policy decides what should happen next, such as “calculate the
   invoice total.” OPA/Rego, LangChain, LangGraph, and other decision engines can be
   used at this boundary.
2. **Implementation:** A provider or registered tool performs the action. The agent
   does not get unlimited control over the entire system.

Every important step is recorded in an append-only event history. This history works
like a security camera and a diary combined. It records the request, decision,
reason, tool or provider, result, failure, retry, and final outcome.

The history can be replayed later without calling the AI model again. This helps with
testing, debugging, audits, and investigating failures.

## Vision

The project aims to make AI agents dependable enough for serious business use.

In short:

> AI should be allowed to help, while important actions remain controlled, visible,
> testable, and recoverable.

SoftwareWorkbench combines the flexibility of AI with the safety practices of
traditional software systems. Workflows should be predictable, explainable,
auditable, secure, and able to recover from known failures.

## Main advantages

- **Safety:** Tools must be registered and authorized before they can be used.
- **Explainability:** Decisions include a rationale and are recorded in the event log.
- **Replay:** A run can be reconstructed without calling the model or provider again.
- **Controlled recovery:** Known failures can be retried or sent to a declared fallback,
  within a fixed attempt limit.
- **Validation:** Incorrect, incomplete, or unexpected results can be rejected before
  they change the workflow.
- **Provider flexibility:** The framework supports OpenAI-compatible models,
  Anthropic, Qwen3, LangChain, LangGraph, and OPA/Rego.
- **Offline testing:** The core runtime can be tested without network access or model
  credentials.
- **Human-controlled learning:** Improvement proposals can be created from past runs,
  but they need explicit approval before they are accepted.
- **Privacy-aware records:** Secret-shaped values are redacted before events are
  stored or hashed.

## Example: invoice processing

The included invoice example shows the idea in a small workflow. It can:

- Check whether an invoice is valid.
- Calculate its subtotal, tax, and total.
- Approve invoices below a limit.
- Send expensive invoices for review.
- Reject invalid invoices.
- Retry a temporary system failure.
- Produce an analytics report.

Think of an AI agent as a clever employee. SoftwareWorkbench is the company’s set of
rules and records around that employee: policies are the rules, tools are approved
equipment, validation is quality checking, event logs are the audit diary, and replay
is reviewing what happened. The agent can work quickly, but it cannot secretly change
the rules or use anything without permission.

### Browser game showcase

The Chrome Dino example demonstrates the same runtime controlling a real-time browser
workflow. The browser sends obstacle state to `DinoPolicy`; SoftwareWorkbench selects
an authorized `game.jump` or `game.stall` tool, records the decision, and returns the
command to the game.

<video controls width="900">
  <source src="https://raw.githubusercontent.com/sandeep-jaiswar/softwareworkbench/production/docs/assets/chrome-dino-session.mp4" type="video/mp4">
</video>

[▶ Play the recorded Dino session](https://raw.githubusercontent.com/sandeep-jaiswar/softwareworkbench/production/docs/assets/chrome-dino-session.mp4)

Run it locally with:

```powershell
python examples/chrome_dino_game.py
```

Then open `http://127.0.0.1:8765`. The Playwright recording helper is
[`examples/record_dino_session.cjs`](examples/record_dino_session.cjs).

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

### Optional Rust decision-model bridge

The Rust model in `D:\decision-model` can be used as an opt-in probabilistic
decision engine through its persistent JSONL bridge. Build it first:

```powershell
Push-Location D:\decision-model
cargo build --release --bin decision-model-bridge
Pop-Location
```

Then compose a workbench with the bridge command. The default bridge has five
options mapped to `inspect`, `implement`, `tool`, `finish`, and `repair`:

```python
from softwareworkbench import SoftwareWorkbench

workbench = SoftwareWorkbench.from_decision_model(
    provider,
    [r"D:\decision-model\target\release\decision-model-bridge.exe"],
)
```

The adapter is intentionally opt-in. Replace its feature encoder with a
domain-specific encoder before relying on model predictions in production, and
use `min_margin` or `max_entropy` to abstain to `inspect` when predictions are
uncertain.

### JevBench integration

The optional [`examples/jevbench_workbench_adapter.py`](examples/jevbench_workbench_adapter.py)
runs JevBench tasks through SoftwareWorkbench and reports both JevBench metrics
and runtime reliability metrics such as event count and replay agreement. It
requires the JevBench repository installed locally. A smoke baseline is useful
for checking the integration, but it is not an official leaderboard result:

```powershell
$env:PYTHONPATH="src"
python examples/jevbench_workbench_adapter.py `
  --tasks build/jevbench-upstream2/datasets/public/original.jsonl `
  --limit 10
```

To evaluate an OpenAI-compatible local model, add `--endpoint` and `--model`.
The generated summary is written to `build/jevbench-workbench-summary.json`.

Repository CI runs the full test suite on Python 3.11, 3.12, and 3.13.
See [`docs/SPECIFICATION.md`](docs/SPECIFICATION.md) for the ASD-STE100-style contract.

