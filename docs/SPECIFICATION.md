# SoftwareWorkbench system specification

This document uses short sentences and controlled language. It is an ASD-STE100-style
working specification. It is not a claim of formal ASD-STE100 compliance.

## Purpose

SoftwareWorkbench runs agent workflows.
The runtime must make each decision visible.
The runtime must record each effect.
The runtime must support replay.

## Terms

- **Goal**: The result that the user requests.
- **Fact**: A value that the runtime accepts as input or observes as output.
- **Decision**: A typed action selected by OPA/Rego.
- **Effect**: A provider operation that implements a decision.
- **Event**: An immutable record of a state transition.
- **Policy version**: The immutable Rego policy version used for a decision.

## Requirements

1. The runtime SHALL use an append-only event stream.
2. Each event SHALL have a sequence number and a content hash.
3. OPA/Rego SHALL be the decision authority. It SHALL be a pure function of committed state, policy version, and explicit inputs.
4. A provider SHALL implement decisions. A provider SHALL NOT select decisions.
5. The runtime SHALL record successful and failed effects.
6. The runtime SHALL bound retries. The runtime SHALL emit a repair event after failure.
7. A replay SHALL use the same event data and policy version.
8. The runtime SHALL reject hidden time, random values, and ambient provider state in decisions.
9. Model output SHALL be validated before it changes state.
10. Token budgets, context selection, and tool permissions SHALL be explicit policy inputs.
11. LangChain and LangGraph adapters SHALL preserve the event and decision contracts.
12. Learning SHALL create a versioned proposal. Learning SHALL NOT silently change policy.
13. Self-healing SHALL use known repair actions. Unknown repair actions SHALL stop safely.
14. Every run SHALL expose goal, current state, selected action, policy version, and outcome.
15. Event delivery SHALL be at least once. Consumers SHALL be idempotent.
16. A replay SHALL rebuild state without calling a provider or a model.
17. A provider result SHALL pass its declared schema before state mutation.
18. LangChain and LangGraph adapters SHALL use their standard `invoke` boundary.
19. Tools SHALL be registered before use.
20. Tool calls SHALL pass authorization and input-schema validation.
21. The tool surface SHALL expose deterministic `list_tools` and `call_tool` operations.
22. The tool surface SHALL expose JSON-RPC 2.0 MCP methods `server/discover`, `tools/list`, and `tools/call`.
23. The MCP boundary SHALL support newline-delimited JSON-RPC over standard input and output.
24. The MCP boundary SHALL return no response for a notification.
25. The framework SHALL provide one composition API for runtime, tools, MCP, and replay.
26. The framework SHALL derive a run report from events without model calls.
27. Offline learning SHALL derive examples from recorded decisions and outcomes.
28. Learning proposals SHALL contain hashes of their evidence.
29. Provider failover SHALL use declared order and SHALL not change the decision.
30. Committed events SHALL map to CloudEvents 1.0 without hidden nondeterministic fields.
31. A user request SHALL normalize into purpose, inputs, outputs, constraints, acceptance, and unknowns.
32. The normalized specification SHALL be reviewable before execution.
33. A run identity SHALL include a canonical fingerprint of its explicit input facts.
34. Every event SHALL carry its run identity. Replay and inspection SHALL isolate runs.
35. The framework SHALL expose Pydantic, SHACL, SPARQL, SWRL, ODRL, and PROV-O boundaries.
36. Missing optional SHACL and SPARQL engines SHALL fail explicitly. They SHALL not silently skip validation.
37. The built-in SWRL and ODRL subsets SHALL be deterministic and bounded.
38. Optional integrations SHALL be installable through named package extras.
39. The framework SHALL expose capability discovery before an integration is used.
40. Consumers SHALL commit receipts only after successful handling.
41. Failed handlers SHALL be retryable. Receipt state SHALL support durable reload.

## Event names

`run.started`, `decision.made`, `effect.succeeded`, `effect.failed`,
`run.repair_requested`, and `run.completed` are the initial event types.

## Acceptance criteria

- A test can run without network access or model credentials.
- The same goal and facts produce the same decision sequence.
- A provider failure produces a bounded repair path.
- An event log is sufficient to inspect why the runtime selected an action.

## Implemented interfaces

The initial kernel provides a JSONL event store for local durable replay.
The store flushes and synchronizes every append.
The store checks sequence numbers and event hashes when it opens.
The kernel provides an adapter for objects with an `invoke` method.
This adapter can wrap a LangChain Runnable or a LangGraph compiled graph.
The runtime publishes committed events to an event bus.
The runtime provides receipt-based duplicate suppression and execution replay.
The runtime emits a deterministic run manifest.
The manifest declares the model, policy version, token budget, tools, and run ID.
Context selection orders items by priority and then by key.
Tool authorization uses an explicit allow-list.
The runtime provides named adapters for LangChain Runnables and compiled LangGraph graphs.
The runtime provides a strict result verifier that rejects missing and unexpected fields.
The runtime provides a controlled tool registry with MCP-style list and call operations.
The runtime provides a stateless MCP JSON-RPC server boundary.
The runtime provides a newline-delimited stdio transport.
The runtime provides OPA HTTP and OPA CLI decision-engine adapters.
The `SoftwareWorkbench` facade composes these interfaces for application code.
The `run_prompt` method normalizes a raw prompt before it starts execution.
The `RunInspector` derives a deterministic report from the event stream.
The `LearningDataset` derives stable DSPy-compatible examples from event history.
The `SoftwareWorkbench` facade exposes the dataset from its committed event log.
The facade exposes semantic validation, query, inference, authorization, and provenance operations.
The `FailoverProvider` supports ordered provider recovery for implementation effects.
The runtime provides CloudEvents 1.0 conversion for committed events.
The `normalize_prompt` function creates a reviewable controlled-language work specification.
The run manifest includes an input fingerprint so different inputs cannot share a run identity.
Replay and inspection select the latest run by default or an explicit run ID.
`SemanticToolchain` binds Pydantic validation, SHACL validation, SPARQL queries,
SWRL inference, ODRL authorization, and PROV-O-compatible provenance records.
The framework includes bounded SWRL-style inference and ODRL-style authorization.
Receipt stores commit only after successful consumer handling and support JSONL reload.
Package extras install LangChain, LangGraph, semantic engines, and DSPy.
Capability discovery reports which optional engines are available.

## Deferred interfaces

The distributed broker, OpenAI adapter, Anthropic adapter, and signed deployment
of a verified Rego bundle are separate increments. Learning proposals are stored
and approved explicitly. They must implement this contract.

