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

## Deferred interfaces

The distributed broker, OpenAI adapter, Anthropic adapter, and signed deployment
of a verified Rego bundle are separate increments. Learning proposals are stored
and approved explicitly. They must implement this contract.

