# SoftwareWorkbench

SoftwareWorkbench is a Python runtime for building reliable, auditable agentic
workflows.

It separates three concerns:

1. A decision engine selects the next typed action.
2. A provider or registered tool performs that action.
3. The runtime validates and records the result in an append-only event stream.

This makes AI-assisted workflows easier to test, inspect, replay, secure, and
recover. SoftwareWorkbench is a developer framework, not a standalone end-user
application.

## Why use it?

AI agents can call the wrong tool, return malformed data, fail halfway through a
workflow, or make decisions that are difficult to explain later. SoftwareWorkbench
adds explicit boundaries around those operations:

- registered tools must pass an allow-list before execution;
- decisions contain an action, arguments, rationale, and policy version;
- provider results can be checked against a declared contract;
- failures can be retried or sent to a bounded fallback;
- committed events are ordered, hashed, correlated, and replayable;
- secret-shaped values are redacted before persistence or hashing;
- learning proposals require explicit approval before adoption.

## Architecture

```text
user prompt
    -> WorkSpecification
    -> RunManifest
    -> decision engine
       (OPA/Rego, LangChain, LangGraph, or custom)
    -> typed Decision
    -> registered tool or implementation provider
    -> result verification
    -> append-only EventLog
    -> event bus / CloudEvents / replay / inspection
```

The core runtime does not require a model account or a network connection. Model
providers and framework integrations sit at the edge of the system.

### Decision versus implementation

The decision engine answers: "What should happen next?"

The provider or tool answers: "How is that action performed?"

For example, a policy may return:

```python
{
    "action": "tool",
    "arguments": {
        "name": "invoice.calculate",
        "arguments": {"quantity": 4, "unit_price": 125.0},
    },
    "rationale": "Calculate the invoice total.",
    "policy_version": "invoice-policy-v1",
}
```

The runtime authorizes the tool, executes it, validates the result, updates state,
and records the lifecycle events.

## Installation

SoftwareWorkbench requires Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

Optional integrations can be installed with extras:

```powershell
python -m pip install -e ".[langchain]"
python -m pip install -e ".[langgraph]"
python -m pip install -e ".[semantic]"
python -m pip install -e ".[all]"
```

## Quick start

Run the test suite:

```powershell
python -m pytest
```

Inspect available integrations and normalize a prompt:

```powershell
softwareworkbench capabilities
softwareworkbench specify "Build an invoice workflow."

# Equivalent module form:
python -m softwareworkbench capabilities
```

## Examples

### Invoice workflow

The local invoice example validates invoices, calculates totals, applies an approval
threshold, retries a simulated transient failure, replays each run, and writes an
analytics dashboard.

```powershell
$env:PYTHONPATH = "src"
python examples\invoice_workflow_demo.py
```

The generated dashboard is written to `build/invoice-analytics.html`.

### Browser game showcase

The Chrome Dino example uses the same runtime to control a real-time browser loop.
The browser sends obstacle state to `DinoPolicy`; SoftwareWorkbench selects an
authorized `game.jump` or `game.stall` tool, records the decision, and returns the
command to the game.

<video controls width="900">
  <source src="https://raw.githubusercontent.com/sandeep-jaiswar/softwareworkbench/production/docs/assets/chrome-dino-session.mp4" type="video/mp4">
</video>

[Play the recorded Dino session](https://raw.githubusercontent.com/sandeep-jaiswar/softwareworkbench/production/docs/assets/chrome-dino-session.mp4)

Run the game locally:

```powershell
$env:PYTHONPATH = "src"
python examples\chrome_dino_game.py
```

Open `http://127.0.0.1:8765` and press `Space` to start. The Playwright recording
helper is [`examples/record_dino_session.cjs`](examples/record_dino_session.cjs).

## Integrations

### OPA and Rego

Use a local OPA CLI or an OPA HTTP service as the decision authority:

```python
from softwareworkbench import SoftwareWorkbench

workbench = SoftwareWorkbench.from_opa_cli(
    provider,
    "policies/default.rego",
)
```

### LangChain and LangGraph

LangChain Runnables and compiled LangGraph graphs can provide the decision boundary
through their standard `invoke` or `ainvoke` methods:

```python
workbench = SoftwareWorkbench.from_langchain(provider, runnable)
workbench = SoftwareWorkbench.from_langgraph(provider, compiled_graph)
```

The adapters normalize framework output into the same typed decision contract used
by OPA/Rego. The core runtime still owns authorization, validation, event logging,
retries, and replay.

### Providers

The package includes boundaries for OpenAI-compatible APIs, Anthropic, Qwen3,
vLLM, SGLang, LangChain Runnables, LangGraph graphs, and test doubles. The kernel
does not require any particular provider.

### Tools and MCP

Tools are registered with an explicit schema and authorized through the same
runtime boundary used by MCP operations:

```python
workbench.register_tool(tool_spec)
result = workbench.call_tool("invoice.calculate", arguments)
```

The built-in semantic tool names cover Pydantic, SHACL, SPARQL, SWRL, ODRL, and
PROV-O when their optional dependencies are available.

### Events, replay, and CloudEvents

Use an in-memory or JSONL event log, subscribe consumers to the event bus, replay a
completed run without calling the model again, or attach a CloudEvents 1.0 sink.
At-least-once delivery is intentional; consumers should use receipt-based
idempotency.

## Configuration

Runtime controls can be loaded from
[`examples/softwareworkbench.toml`](examples/softwareworkbench.toml):

```python
from softwareworkbench import SoftwareWorkbench, WorkbenchConfig

config = WorkbenchConfig.from_toml("examples/softwareworkbench.toml")
workbench = SoftwareWorkbench.from_config(provider=None, config=config)
```

Configuration can select a durable JSONL event log, OPA CLI or HTTP, a local
Qwen3-compatible provider, authorized tools, ODRL policies, token budgets, and
bounded retry attempts.

### Optional profiling

Enable the built-in profiler to measure decision, provider/tool, event append,
and total-run phases. It is disabled by default and does not change committed
event payloads or hashes:

```python
from softwareworkbench import Profiler, SoftwareWorkbench

profiler = Profiler(enabled=True)
workbench = SoftwareWorkbench(
    provider,
    profiler=profiler,
)
workbench.run("Build the invoice report.")
profiler.report().write_json("build/profile.json")
```

The report contains per-run timings and aggregate count, total, average, minimum,
maximum, and failure statistics for each phase. The same `profiler` argument is
accepted by `SoftwareWorkbench.from_config(...)` and asynchronous execution.
Profiling remains opt-in, so applications that do not provide a profiler pay no
profiling clock or serialization cost.

Each execution has a unique `run_id` for event correlation. The run manifest also
contains a stable `run_fingerprint` derived from the goal, policy, model, inputs,
budgets, tools, and retry bound. Use the fingerprint for reproducibility and cache
comparison; use `run_id` for execution identity and replay.

JSONL durability calls `fsync` after every append by default. For workloads where
batched durability is acceptable, construct `JsonlEventLog(path, sync_every=N)` to
sync every N appends instead.

## Project layout

| Path | Responsibility |
| --- | --- |
| `src/softwareworkbench/runtime.py` | Synchronous execution state machine |
| `src/softwareworkbench/async_runtime.py` | Asynchronous execution |
| `src/softwareworkbench/workbench.py` | High-level composition API |
| `src/softwareworkbench/rego.py` | OPA/Rego decision engines |
| `src/softwareworkbench/adapters.py` | LangChain and LangGraph adapters |
| `src/softwareworkbench/tools.py` | Tool registration and authorization |
| `src/softwareworkbench/events.py` | Event delivery, replay, and receipts |
| `src/softwareworkbench/verification.py` | Provider result contracts |
| `src/softwareworkbench/healing.py` | Bounded repair actions |
| `src/softwareworkbench/learning.py` | Offline datasets and approval-gated proposals |
| `docs/ARCHITECTURE.md` | Component ownership and deployment profiles |
| `docs/SPECIFICATION.md` | System contract and acceptance criteria |
| `tests/` | Runtime and integration tests |

## Optional decision-model bridge

The Rust model in `D:\decision-model` can be used through its persistent JSONL
bridge:

```powershell
Push-Location D:\decision-model
cargo build --release --bin decision-model-bridge
Pop-Location
```

```python
workbench = SoftwareWorkbench.from_decision_model(
    provider,
    [r"D:\decision-model\target\release\decision-model-bridge.exe"],
)
```

The bridge is opt-in. Replace its feature encoder with a domain-specific encoder
before relying on model predictions in production, and configure abstention for
uncertain predictions.

## JevBench integration

[`examples/jevbench_workbench_adapter.py`](examples/jevbench_workbench_adapter.py)
runs JevBench tasks through SoftwareWorkbench and reports both benchmark metrics
and runtime reliability metrics such as event count and replay agreement. It
requires a local JevBench checkout.

## Security

See [`SECURITY.md`](SECURITY.md) for supported versions and vulnerability reporting.
Do not place API keys or other secrets in goals, facts, tool arguments, or provider
responses. SoftwareWorkbench redacts common secret-shaped fields before event
hashing and persistence, but applications remain responsible for safe inputs.

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) - execution flow, ownership, invariants, and deployment profiles
- [`docs/SPECIFICATION.md`](docs/SPECIFICATION.md) - system contract and interfaces
- [`examples/softwareworkbench.toml`](examples/softwareworkbench.toml) - local configuration example

## License

No license file is currently included in this repository. Add a `LICENSE` file
before distributing the project under an open-source license.
