# Observability & Audit: Checklist

## Non-functional requirements

Targets to start from; replace them with your own. Measured in the regulated chatbot: [time per layer](../../benchmarks/results/layers.md).

| Area | Target | Notes |
|---|---|---|
| Latency (p95 added by the three layers) | 2 ms with local files | Measured: about 1.6 ms at p95 (gate 0.12, trace 0.43, audit 1.02), with spans and metrics in memory. `fsync` happens at checkpoints only |
| Completeness | Every request has exactly one audit record | `eap.requests` and the record count must match per interval; `eap.audit.failures` must stay at 0 |
| Evidence window | At most one checkpoint interval of records can disappear unnoticed | Default 1000 records or 60 s; set it from what an attacker deleting records would cost you |
| Verification | `verify` runs on a schedule and before the log is given to anyone | It reads the log and the checkpoints only, so it can run where the log is stored |
| Availability | Tracing never slows or fails a request; the gate blocks only when audit writes fail | The exporter queues and drops; the gate is optional |
| Retention | Per tenant and per legal duty, by whole days | The checkpoint store's retention lock must be longer than the log's |
| Multi-tenancy | The tenant in every record, span, and metric | From the API key, never from the request |

## Risks and limits

| Risk or limit | Impact | Mitigation |
|---|---|---|
| Checkpoint store on the same host (the reference) | Whoever controls the host can rewrite the log and its checkpoints | Write-once storage or a separate service in production |
| HMAC signing key | Verifiers need the secret key, so they could also sign | An asymmetric key in a KMS or HSM |
| Records after the last checkpoint | Can be deleted, or lost in a power cut, without a trace | A shorter interval; a write-ahead record where every request must be recorded |
| The request whose audit write failed | Was answered without a record | The gate stops the next ones; a write-ahead record stops this one |
| Spans built after the request | Start times are worked out, not measured; no trace context reaches providers | Live spans in the pipeline, if a deployment needs them |
| GenAI conventions at Development status | Attribute names may change | Set in one place ([trace.py](reference/src/eap_observability/trace.py)), checked against the conventions on 2026-12-11 |
| One chain per running copy | An auditor verifies several chains | `verify` takes a folder of chains, or chosen chains with `--chain` |
| Canonical JSON defined by Python | A verifier in another language must match the bytes | RFC 8785 (JCS) if other verifiers are needed |

## Anti-patterns

- **Logging the prompt "just for debugging":** the log becomes the most sensitive store the platform has, with the widest access. Keep IDs; keep samples, if any, elsewhere.
- **A denylist of fields to remove:** a new field leaks until someone notices. Copy an allowlist.
- **Calling a hash chain tamper-proof:** it shows changes; it doesn't prevent them. Anchor the checkpoints out of the host's reach.
- **Sampling the audit log:** sample traces for cost, never audit records.
- **Request IDs or callers as metric labels:** unbounded series, and per-person tracking.
- **Exporting spans in the request:** a slow collector slows every user. Queue and batch.
- **Ordering records by time:** clocks jump. Order by sequence number.
- **The signing key in the config file:** anyone who reads the config can forge checkpoints. Name an environment variable or a KMS key.

## Production-readiness checklist

For teams taking this layer beyond the reference skeleton.

**Audit log**
- [ ] Checkpoints in write-once storage or a separate append-only service, with a retention lock longer than the log's
- [ ] Signing key in a KMS or HSM; the public key given to auditors
- [ ] `verify` scheduled, and its failures alerted
- [ ] Record counts compared with request counts
- [ ] Retention per tenant agreed, and erasure requests reviewed with legal and privacy teams
- [ ] The gate on or off, decided and written down; the write-ahead record considered

**Traces and metrics**
- [ ] No content attributes in spans, also from other instrumentation the application installs
- [ ] The trace backend's access control and retention set, as for any store of request data
- [ ] Sampling chosen for traces
- [ ] Alerts on `eap.audit.failures`, block rates per layer, and latency per layer

**Tests**
- [ ] Marker text in prompts, replies, metadata, and errors appears in no record, span, or metric
- [ ] Edits, deletions, insertions, reordering, and a rewritten chain are found by `verify`
