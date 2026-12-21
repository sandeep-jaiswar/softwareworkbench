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
The runtime SHALL not record `switch_provider` when no declared fallback provider
exists. It SHALL record the actual bounded retry action.
14. Every run SHALL expose goal, current state, selected action, policy version, and outcome.
15. Event delivery SHALL be at least once. Consumers SHALL be idempotent.
16. A replay SHALL rebuild state without calling a provider or a model.
17. A provider result SHALL pass its declared schema before state mutation.
18. LangChain and LangGraph adapters SHALL use their standard `invoke` boundary.
19. LangChain and LangGraph decision adapters SHALL return the same typed decision contract as OPA/Rego.
20. Tools SHALL be registered before use.
21. Tool calls SHALL pass authorization and input-schema validation.
22. The tool surface SHALL expose deterministic `list_tools` and `call_tool` operations.
23. The tool surface SHALL expose JSON-RPC 2.0 MCP methods `server/discover`, `tools/list`, and `tools/call`.
24. The MCP boundary SHALL support newline-delimited JSON-RPC over standard input and output.
25. The MCP boundary SHALL return no response for a notification.
26. The MCP boundary SHALL support a transport-neutral Streamable HTTP handler.
27. The MCP boundary SHALL support JSON-RPC batches and omit notification responses.
28. The framework SHALL provide one composition API for runtime, tools, MCP, and replay.
28a. The framework SHALL derive a run report from events without model calls.
28b. Offline learning SHALL derive examples from recorded decisions and outcomes.
29. Learning proposals SHALL contain hashes of their evidence.
30. Learning proposal approval SHALL support minimum-metric and evidence gates.
31. Provider failover SHALL use declared order and SHALL not change the decision.
31a. Committed events SHALL map to CloudEvents 1.0 without hidden nondeterministic fields.
32. A user request SHALL normalize into purpose, inputs, outputs, constraints, acceptance, and unknowns.
33. The normalized specification SHALL be reviewable before execution.
34. A run identity SHALL include a canonical fingerprint of its explicit input facts.
35. Every event SHALL carry its run identity. Replay and inspection SHALL isolate runs.
36. The framework SHALL expose Pydantic, SHACL, SPARQL, SWRL, ODRL, and PROV-O boundaries.
The built-in Pydantic tool SHALL support stable registered model names for
serialized MCP and JSON-RPC calls.
The built-in SHACL and SPARQL tools SHALL support stable registered graph names
for serialized MCP and JSON-RPC calls.
37. Missing optional SHACL and SPARQL engines SHALL fail explicitly. They SHALL not silently skip validation.
38. The built-in SWRL and ODRL subsets SHALL be deterministic and bounded.
39. Optional integrations SHALL be installable through named package extras.
40. The framework SHALL expose capability discovery before an integration is used.
41. Consumers SHALL commit receipts only after successful handling.
42. Failed handlers SHALL be retryable. Receipt state SHALL support durable reload.
43. Event log append SHALL serialize concurrent writers and preserve sequence integrity.
44. Providers SHALL support deterministic input and output token-budget enforcement.
45. OpenAI-compatible providers SHALL be reusable for Qwen3 and other compatible models.
46. The framework SHALL provide an Anthropic Messages implementation adapter.
47. The framework SHALL provide an OpenAI Chat Completions implementation adapter.
48. The framework SHALL provide a dependency-free CLI for capability checks and prompt normalization.
49. Successful effects SHALL record input and output token usage when available.
50. Run reports SHALL aggregate recorded input and output token usage.
51. Run reports SHALL expose decision rationale and policy version for every decision.
52. Tool calls SHALL support ODRL authorization in addition to the allow-list.
53. Production runs SHALL be able to fail closed when decision policy versions differ.
54. Replay SHALL verify event sequence and content hashes before state reconstruction.
55. Prompt normalization SHALL report deterministic controlled-language review notes
    for vague terms, overlong purposes, and multiple actions. It SHALL NOT silently
    change the user request.
56. OPA CLI evaluation SHALL support verification of the expected Rego bundle digest.
The digest SHALL support a single policy file and a directory with stable relative
path and content ordering.
57. Event delivery SHALL support asynchronous consumers without changing event identity.
58. The framework SHALL provide an asynchronous runtime with the same event and replay contracts.
59. The composition API SHALL expose asynchronous execution.
60. Asynchronous execution SHALL support the same strict policy-version gate as synchronous execution.
61. Repository changes SHALL run the full test suite in continuous integration.
62. Architecture documentation SHALL define component ownership and invariants.
63. Event sealing SHALL redact secret-shaped fields before hashing and persistence.
64. Tool execution SHALL optionally emit called, succeeded, and failed lifecycle events.
65. Verified committed events SHALL be replayable to consumers without provider execution.
66. The composition API SHALL bind tool lifecycle events to its committed event log and bus.
67. Asynchronous execution SHALL include the same authorized tools and usage records as synchronous execution.
68. Offline learning datasets SHALL expose a stable version derived from source events and examples.
69. Learning proposals SHALL record the dataset version used by the DSPy optimizer.
70. The built-in Rego fixture SHALL use the runtime policy version when strict gating is enabled.
71. Offline learning SHALL correlate decisions and outcomes by run identity.
72. Capability discovery SHALL report the built-in SWRL, ODRL, and PROV-O subsets.
73. The built-in `reduce_context` repair SHALL deterministically reduce context before retry.
74. Model adapters SHALL preserve provider-reported input and output token usage when available.
75. Provider wrappers SHALL preserve provider-reported usage metadata after successful execution.
76. The async usage tracker SHALL preserve the same estimated usage contract as the sync tracker.
77. Prompt normalization SHALL extract supported controlled labels without hidden inference.
78. Result verification wrappers SHALL preserve provider-reported usage metadata.
79. Result verification SHALL reject boolean values where an integer is required.
80. Async result verification SHALL await provider output before schema validation.
81. LangChain and LangGraph SHALL expose async runnable adapters through `ainvoke` when available.
82. LangChain and LangGraph SHALL expose async decision adapters through `ainvoke` when available.
83. Decision-engine failures SHALL be committed and follow the same bounded repair path as provider failures.
84. Decision-failure repairs SHALL apply the same deterministic context reduction as provider-failure repairs.
85. MCP invalid tool-call parameters SHALL return JSON-RPC error code `-32602` without tool execution.
86. MCP batches SHALL return an invalid-request response for each malformed non-object item.
87. Run inspection SHALL report decision-engine failures separately from effect failures.
88. Async event replay SHALL verify committed events before publishing them to awaitable consumers.
89. Async provider routing SHALL preserve declared failover order and token-budget enforcement.
90. Durable receipt commits SHALL serialize the file write and remain idempotent on repeat.
91. Learning proposal writes SHALL be synchronized and flushed before returning.
92. The composition API SHALL create DSPy proposals from committed history with policy and evidence bindings.
93. Event sealing SHALL redact secret fields independent of key casing or separator style.
94. TOML configuration SHALL expose the strict policy-version enforcement gate.
95. The composition API SHALL support replay and inspection by explicit run identity.
96. Bound tool events SHALL carry the active workbench run identity when one exists.
97. The composition API SHALL establish run identity before provider execution for in-run tool calls.
98. The composition API SHALL replay committed events through its synchronous and asynchronous buses.
99. Policy repair decisions SHALL validate known actions and stop safely on unknown actions.
100. The workbench async facade SHALL await asynchronous bus consumers during execution.
101. The tool registry SHALL provide an async call boundary for awaitable handlers.
102. Async tool lifecycle events SHALL await asynchronous event sinks before the call returns.
103. MCP SHALL provide an async JSON-RPC boundary for awaitable tool handlers.
104. MCP SHALL provide an async newline-delimited stdio transport boundary.
105. MCP SHALL provide an async Streamable HTTP boundary for awaitable tool handlers.
106. Capability discovery SHALL report built-in OPA/Rego, Qwen3, MCP, and CloudEvents boundaries.
107. Qwen3 vLLM and SGLang adapters SHALL provide asynchronous OpenAI-compatible execution.
108. OpenAI and Anthropic adapters SHALL provide non-blocking asynchronous execution.
109. OPA HTTP and CLI decision adapters SHALL provide non-blocking asynchronous execution.
110. The composition API SHALL optionally persist learning proposals without approving them.
111. The composition API SHALL expose explicit metric and evidence gates for proposal approval.
112. DSPy proposal fingerprints SHALL not depend on object memory addresses.
113. Runtime controls SHALL be loadable from TOML without hidden ambient state.
114. Rejected decisions SHALL be committed with a rejection event and failed run outcome before the error is raised.
115. Run inspection SHALL report decision rejections separately from decision-engine failures.
116. A decision with action `tool` SHALL execute the named registered tool through
    the same authorization and lifecycle-event boundary as direct tool calls.
117. A tool decision SHALL update execution facts only after successful tool
    completion. Tool failure SHALL follow the bounded repair path.

## Event names

`run.started`, `decision.made`, `decision.failed`, `decision.rejected`,
`effect.succeeded`, `effect.failed`, `run.repair_requested`, `run.completed`,
`tool.called`, `tool.succeeded`, and `tool.failed` are the event types.
Learning lifecycle events are `learning.proposed` and `learning.approved`.

## Acceptance criteria

- A test can run without network access or model credentials.
- The same goal and facts produce the same decision sequence.
- A provider failure produces a bounded repair path.
- An event log is sufficient to inspect why the runtime selected an action.

## Implemented interfaces

The initial kernel provides a JSONL event store for local durable replay.
The store flushes every append. With the default `sync_every=1`, it also
synchronizes every append; when batching is configured, it synchronizes after
each N appends on that log instance.
The store checks sequence numbers and event hashes when it opens.
The kernel provides an adapter for objects with an `invoke` method.
This adapter can wrap a LangChain Runnable or a LangGraph compiled graph.
The runtime publishes committed events to an event bus.
The runtime provides receipt-based duplicate suppression and execution replay.
The runtime emits a deterministic run manifest.
The manifest declares the model, policy version, token budget, tools, and run ID.
The manifest declares a generated unique execution `run_id`; callers that supply
an explicit ID are responsible for its uniqueness. It also declares a stable
`run_fingerprint`; equivalent workloads may share a fingerprint but never an
execution identity.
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
The run report includes the ordered provider path used by successful and failed effects.
The run report includes final facts reconstructed from committed successful effects.
Inspection SHALL verify event sequence and content hashes before reporting a run.
The `LearningDataset` derives stable DSPy-compatible examples from event history.
The composition API can export a canonical, integrity-checked dataset record for
offline optimization.
When DSPy is installed and a DSPy optimizer is supplied, the learner passes native
`dspy.Example` values. The dependency-free path passes plain mappings.
Decision events include the committed goal, facts, and attempt count used to select the action.
The `SoftwareWorkbench` facade exposes the dataset from its committed event log.
The facade exposes semantic validation, query, inference, authorization, and provenance operations.
The facade exposes stable named semantic tool operations for Pydantic, SHACL, SPARQL, SWRL, ODRL, and PROV-O.
Semantic tool calls emit the same committed lifecycle events as registered tools.
The workbench SHALL register those semantic operations in its normal tool and MCP
discovery surface; authorization SHALL use the configured tool allow-list.
The asynchronous facade SHALL await semantic-tool lifecycle consumers.
Synchronous semantic engines SHALL run outside the asynchronous event loop.
Synchronous providers and decision engines SHALL run outside the asynchronous event loop.
Durable event commits SHALL run outside the asynchronous event loop.
Asynchronous usage tracking SHALL also offload synchronous providers from the event loop.
The `FailoverProvider` supports ordered provider recovery for implementation effects.
The runtime provides CloudEvents 1.0 conversion for committed events.
The runtime provides a synchronous and asynchronous CloudEvents publisher boundary.
The composition API SHALL provide a first-class subscription that publishes every
committed bus event through that CloudEvents boundary.
CloudEvents received at the framework boundary SHALL verify the committed event
ID against the event type, sequence, and content before acceptance.
CloudEvents accepted at the framework boundary SHALL retain the same secret
redaction applied during event sealing.
The composition API SHALL optionally apply result verification to the primary and
declared fallback providers before effects change execution state.
The composition API SHALL support deterministic priority-ordered context selection
under the configured input-token budget for synchronous and asynchronous runs.
Asynchronous budget and failover provider wrappers SHALL offload synchronous
implementations from the event loop.
Synchronous execution SHALL not silently drop awaitable event consumers.
The composition API SHALL expose ODRL policies for registered-tool authorization.
Asynchronous learning proposal creation and approval SHALL offload optimizer and
durable-store work from the event loop and await lifecycle-event commits.
Learning proposal approval SHALL serialize lookup, gate checks, and durable status
transition so that only one concurrent approval can succeed.
Event-log snapshots SHALL use the same synchronization boundary as appends.
The configuration factory SHALL preserve declared fallback providers, result
verification, and ODRL tool policies.
The composition API SHALL provide first-class LangChain and LangGraph decision
constructors without making either dependency mandatory for the core runtime.
The composition API SHALL provide first-class OPA HTTP and OPA CLI decision
constructors.
The OPA HTTP constructor SHALL accept an injectable transport for local and
test execution.
The asynchronous facade SHALL promote those constructors to `ainvoke` adapters
when the supplied runnable or graph provides an asynchronous boundary.
TOML configuration SHALL support ODRL policies under `odrl.policies`.
Provider configuration SHALL accept `qwen3`, `vllm`, and `sglang` kinds for
OpenAI-compatible local execution.
TOML configuration SHALL expose the bounded self-healing limit as
`runtime.max_attempts`.
The run manifest and run identity SHALL include the configured maximum-attempts
bound.
The configured maximum-attempts bound SHALL be an explicit input to fixture and
OPA decision evaluation.
Decision engines SHALL receive the configured token budget and authorized tool
names as explicit JSON-compatible inputs.
Decision engines SHALL receive the active policy version as an explicit input.
Decision engines SHALL receive the configured maximum-attempts bound as an
explicit input.
Decision adapters SHALL receive an isolated fact projection. They SHALL NOT
mutate execution state through the decision input object.
Decision events SHALL record the same complete policy-input projection.
Run inspection SHALL expose the maximum-attempts bound from the manifest.
Provider wrappers SHALL not change the model identity used to derive workbench
run IDs or event correlation.
Synchronous semantic calls made inside an active event loop SHALL schedule their
committed lifecycle events without leaking unawaited coroutines.
PROV-O tool success events SHALL include the canonical activity, entity, and
`prov_o` relations used for the provenance result.
Direct semantic-tool calls SHALL use the same allow-list and ODRL authorization
gate as registered-tool calls.
Asynchronous registered-tool calls SHALL offload synchronous handlers from the
event loop and SHALL preserve called/succeeded/failed event ordering.
Asynchronous ODRL authorization SHALL offload synchronous policy engines from the
event loop.
Validated Pydantic tool outputs SHALL serialize through their model dump before
canonicalization and event publication.
Registered SHACL and SPARQL results SHALL serialize RDF/result objects into a
deterministic JSON-compatible representation before publication.
Tool lifecycle events SHALL use a deterministic JSON-compatible projection of
arguments without changing the arguments passed to the handler.
Asynchronous CloudEvents publication SHALL offload synchronous sinks from the
event loop and SHALL await native or hybrid asynchronous sinks.
The `normalize_prompt` function creates a reviewable controlled-language work specification.
The run manifest includes an input fingerprint so different inputs cannot share a run identity.
Replay and inspection select the latest run by default or an explicit run ID.
`SemanticToolchain` binds Pydantic validation, SHACL validation, SPARQL queries,
SWRL inference, ODRL authorization, and PROV-O-compatible provenance records.
The framework includes bounded SWRL-style inference and ODRL-style authorization.
Receipt stores commit only after successful consumer handling and support JSONL reload.
In-memory and JSONL event logs serialize concurrent appends.
`BudgetedProvider` enforces approximate deterministic token limits around providers.
`UsageTrackingProvider` records deterministic estimated usage in effect events.
`RunReport` aggregates token usage for operator inspection.
Decision traces preserve rationale and policy version for each action.
Decision and effect failures preserve stable error codes, retryability, and
suggested repairs without persisting raw exception messages.
ToolRegistry can apply per-tool ODRL policies after coarse allow-list checks.
Strict runtime mode rejects decisions from an unexpected policy version.
ExecutionReplayer verifies sequence and content integrity before replay.
OpaCliDecisionEngine can verify the Rego bundle digest before evaluation.
AsyncInMemoryEventBus supports awaitable consumers with the same event envelope.
AsyncAgentRuntime supports awaitable decision engines and implementation providers.
SoftwareWorkbench exposes the async runtime through `run_async`.
Package extras install LangChain, LangGraph, semantic engines, and DSPy.
Capability discovery reports which optional engines are available.
`WorkbenchConfig` loads model, policy, tools, and token budgets from TOML.
`WorkbenchConfig` can select a durable JSONL event log with the `event_log` setting.
Relative event-log paths SHALL resolve relative to the configuration file.
Relative OPA policy-bundle paths SHALL resolve relative to the configuration file.
`WorkbenchConfig` can select the fixture, OPA HTTP, or OPA CLI decision engine explicitly.
`WorkbenchConfig` can construct Qwen3, vLLM, SGLang, OpenAI, or Anthropic providers.
Hosted provider credentials SHALL use an explicitly named environment variable.
Async runs SHALL use the non-blocking adapter for a configured OPA HTTP or CLI engine.

## Deferred interfaces

The distributed broker and signed deployment of a verified Rego bundle remain
deployment extensions. OpenAI and Anthropic adapters are available for implementation effects.
Learning proposals are stored and approved explicitly. They must implement this
contract.

