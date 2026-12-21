# Enterprise readiness

SoftwareWorkbench already provides the execution kernel: typed decisions,
authorization, append-only events, replay, redaction, bounded repair, and
offline learning gates. The remaining work for an enterprise deployment is
primarily operational and product-level.

## Implemented baseline

- CI runs the test suite on Python 3.11, 3.12, and 3.13 and builds a wheel.
- Event records are hash-sealed, redacted, ordered, and replay-verified.
- The composition API exposes `health()` and `readiness()` for local, fast
  process checks. These checks do not call a model or network dependency.
- Policy versions, tool permissions, result schemas, provider failover, and
  learning approval gates are explicit controls.

## Priority gaps before enterprise production

1. **Durable service storage:** provide a transactional PostgreSQL/event-broker
   implementation of `EventLog` and `ReceiptStore`; JSONL is appropriate for
   local durable use, not multi-replica coordination.
2. **Identity and tenancy:** bind authenticated principal, tenant, and request
   correlation identifiers to the run manifest and authorization context.
3. **Observability:** add OpenTelemetry traces, metrics for latency/tokens/
   retries/failures, and structured logs with secret-safe correlation fields.
4. **Network policy:** configure TLS verification, proxy support, request
   timeouts, retry budgets, and circuit breakers for every remote adapter.
5. **Deployment contract:** publish a supported container image, Helm/Kubernetes
   probes, resource limits, migration procedures, and backup/restore guidance.
6. **Governance:** add a license, API compatibility policy, SBOM/signing,
   dependency scanning, threat model, audit-log retention policy, and SLOs.
7. **Operations UI/API:** expose authenticated run inspection, cancellation,
   replay jobs, policy rollout status, and consumer lag without granting tool
   execution privileges.

The first three items are the critical path for a hosted enterprise service.
The current runtime can be embedded in such a service because its event and
replay contracts are provider-neutral.
