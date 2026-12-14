# Observability & Audit: Design

## Goals and non-goals

**Goals**
- Answer "what happened to this request, and why" from one record: every layer's decision and reason, the model, tokens, cost, and timings.
- Make the audit log **tamper-evident**: a changed, deleted, inserted, or reordered record is found by a check anyone with the log and the checkpoints can run.
- Show where time goes and how often each layer blocks, as traces and metrics that existing tools read (OpenTelemetry).
- Record IDs, codes, counts, and timings only, never prompts, replies, or restored personal data, and prove it with a test.
- Let a regulated deployment refuse requests it can't audit.

**Non-goals**
- A log store, search, or dashboards. Traces and metrics go to tools built for them; the audit log goes to the operator's storage.
- **Tamper-proof** storage. A hash chain shows that records were changed; only storage the host can't change (write-once) keeps them from being changed. This layer provides the first and plugs into the second.
- Prompt and reply capture for debugging or evaluation. If a team needs samples, they are a separate, access-controlled store with its own retention, outside this layer; see [Decision guide](#decision-guide).
- Alerting rules. Metrics are exported; alerts are set in the monitoring tool.

## Where it sits

The package provides three layers:

```text
pre:     observability.audit_gate → gateway.admit → finops.budget_check → sanitization → guardrails.input
call:    gateway
post:    guardrails.output → sanitization.detokenize
finally: finops.meter → observability.trace → observability.audit
```

| | `observability.audit_gate` | `observability.trace` | `observability.audit` |
|---|---|---|---|
| **Stage** | `pre`, first | `finally`, after `finops.meter` | `finally`, last |
| **What it does** | Blocks new requests while the audit log can't be written | Builds spans and metrics from the request's trace | Writes the hash-chained audit record |
| **Default fail mode** | `closed`: if the gate can't tell, it doesn't let the request through | `open`: losing a trace must never cost a user their reply | `open`, because a `finally` layer can't block: the reply is already fixed ([ADR-0002](../../adr/0002-shared-interface.md)) |
| **Default timeout** | 50 ms | 100 ms | 1000 ms |
| **Needed** | Optional; on in the regulated chatbot | Optional | Replaces the pipeline's minimal `audit` step |

**Why a gate in `pre`.** A `finally` layer runs after the reply is fixed, so a failed audit write can't stop that reply. The gate makes the failure stop the *next* requests: the audit layer marks the log unhealthy when a write fails, and the gate blocks with `audit_unavailable` until a write succeeds again. One request can be answered without a record; the record of the failure is the `layer_error` flag in the trace and a counter in the metrics. A deployment that can't accept even one needs a write-ahead record (see [Patterns and trade-offs](#patterns-and-trade-offs)).

**Why the audit layer is last.** It records the layers that ran before it, including `observability.trace`, so the record shows whether tracing failed. It can't record itself; a failed audit write shows in the metrics and in the gate.

## Components

```mermaid
flowchart LR
    subgraph finally
      T[observability.trace] -->|spans| X[Span exporter]
      T -->|counts, timings| M[Metrics]
      A[observability.audit] -->|record| R[Record builder]
      R -->|chained line| S[(Audit segments)]
      A -->|every N records or T seconds| C[Checkpoint signer]
      C -->|signed head| K[(Checkpoint store)]
    end
    subgraph pre
      G[observability.audit_gate] -->|healthy?| S
    end
    V[verify command] -.->|reads| S
    V -.->|reads| K
```

| Component | Responsibility |
|---|---|
| **Record builder** | Copies a fixed list of fields from the context, as the minimal audit step does today: request ID, tenant, caller, outcome, decisions and reasons per layer, findings (labels and counts), model, tokens, FinOps' checked cost fields, and timings. Never reads messages, the response, or exception text. Adds the trace ID, so the record and the trace can be joined |
| **Chain writer** | Gives each record a sequence number and the hash of the record before it, hashes it, and appends one JSON line to the current segment |
| **Checkpoint signer** | Every N records or T seconds, signs the chain's head (chain ID, sequence number, hash, time) and sends it to the checkpoint store |
| **Checkpoint store** | Keeps the signed heads somewhere the writing host can't change. In the reference: a separate local file, as a stand-in. In production: write-once storage or a separate service |
| **Health** | Set unhealthy by a failed write or checkpoint; read by the gate |
| **Span builder** | After the request, turns `context.trace` into one span per request, one per layer, and one for the model call, with fixed attributes |
| **Span exporter** | In memory by default; with the `otel` extra, any OpenTelemetry span processor and exporter, such as OTLP, batched so the request never waits on the network |
| **Metrics** | Counters and histograms with a fixed set of labels; in memory by default, OpenTelemetry as the optional extra |
| **Verify command** | Reads segments and checkpoints and reports the first record where the chain breaks, or that it is intact |

## The audit record

The fields of today's [minimal audit record](../../pipeline/src/eap_pipeline/audit.py), plus five: `chain`, `seq`, `prev`, `hash`, and `trace_id`. Synthetic example, shortened:

```json
{"chain": "chatbot-20261211t090000z-a1b2c3", "seq": 42, "prev": "9f2c…e1", "time": "2026-12-11T09:00:01.234Z",
 "request_id": "req-7d1f…", "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "tenant": "support", "caller": "chatbot-app",
 "outcome": "blocked", "decisions": {"guardrails.input": "block", "…": "…"}, "reasons": {"guardrails.input": ["prompt_injection"]},
 "findings": [{"layer": "guardrails.input", "kind": "prompt_injection", "label": "", "count": 1, "score": 1.0}],
 "model": {"provider": null, "name": null, "attempts": 0, "finish_reason": null}, "tokens": {"input": 0, "output": 0},
 "cost": {"cost": "0", "currency": "USD", "priced": true, "route": null, "month": "2026-12"},
 "latency_ms": {"total": 1.96, "model": null}, "hash": "3b7e…a0"}
```

| Field | Meaning |
|---|---|
| `chain` | Which chain the record belongs to: one per running copy of the service, named by a prefix, its start time, and a random part. Copies never share a chain, so they never wait for each other |
| `seq` | 1, 2, 3… within the chain. Order is defined by `seq`, not by `time`, so a clock change can't reorder records |
| `prev` | The `hash` of the record before it; for the first record of a chain, 64 zeros |
| `hash` | SHA-256 of the record without `hash`, in its canonical form (below), as hex |
| `trace_id` | The OpenTelemetry trace ID of the request, so the record and its spans can be joined. Random, not derived from the request |

**Canonical form.** The bytes that are hashed: the record as JSON with keys sorted, no spaces (`separators=(",", ":")`), UTF-8 without escaping. The writer and the verifier are the same Python code, so they agree. A verifier in another language must produce the same bytes; if that is needed, move to [RFC 8785 (JSON Canonicalization Scheme)](https://www.rfc-editor.org/rfc/rfc8785), which defines them for every language.

**What a record never holds:** messages, the system prompt, the reply, restored personal data, tool arguments, provider error text, exception messages (only the exception's type), or any metadata field that isn't on the list. The list is an allowlist in code, not a filter of things to remove: a field a new layer adds can't reach the log until someone adds it to the list on purpose.

## Tamper evidence

**What the chain alone detects.** Each record carries the hash of the one before it, so:

| Change | Found by `verify` because |
|---|---|
| A field in a record is edited | Its `hash` no longer matches its content |
| A record is deleted from the middle | The next record's `prev` doesn't match, and `seq` has a gap |
| A record is inserted | Its `seq` repeats or its `prev` doesn't match |
| Two records are swapped | `seq` goes backwards and `prev` doesn't match |
| The last line is cut off by a crash | Reported as an incomplete last line, separately from tampering |

**What the chain alone can't detect.** Whoever can write the file can also recompute every hash after their change, or delete the last records. A hash chain on its own proves nothing against the host's administrator. That is why there are checkpoints:

- **Signed heads, kept elsewhere.** Every N records (default 1000) or T seconds (default 60), the signer signs `chain`, `seq`, `hash`, and the time, and sends it to the checkpoint store. `verify` checks that every checkpoint's `hash` is the hash of the record with that `seq`. A rewritten chain no longer matches the heads already stored.
- **The store must be out of the host's reach.** A checkpoint store on the same disk is a stand-in for the demo, and the threat notes rate it **High**. In production: write-once storage with a retention lock (for example S3 Object Lock in compliance mode, or an Azure immutable blob container with a locked policy), or a separate service the platform's hosts can only append to.
- **The signing key isn't on the host's disk.** The reference signs with HMAC-SHA256 and a key read from an environment variable named in the config (never the key itself in the config), so it runs offline with the standard library. A verifier needs the same key. In production, sign with an asymmetric key held in a KMS or HSM: the host can ask for signatures but can't read the key, and auditors verify with the public key alone.
- **What is still lost.** Records after the last checkpoint can be deleted without a trace; the interval is the most that can disappear unnoticed. An attacker who controls the host can sign new heads from then on; heads stored before that stay safe.

**Writing to disk.** Each record is written and flushed to the operating system at once; the segment is synced to the disk (`fsync`) at each checkpoint, not on every record. The [FinOps benchmark](../../benchmarks/results/finops.md) shows what waiting for the disk on every request costs (about 5 ms); a power cut can lose the records since the last sync, which is the same window as above.

**Segments and retention.** A chain is written to files of one day each (`<chain>/<date>.jsonl`). The first record of a new day carries the `prev` of the last record of the day before, so the chain continues across files. Retention deletes whole days: `verify` then starts at the oldest kept file, whose first `prev` must match a stored checkpoint.

## Traces

Built after the request, in `finally`, from what the pipeline recorded:

| Span | Attributes |
|---|---|
| **The request** (root) | `eap.request_id`, `eap.tenant`, `eap.outcome`, `eap.stream_complete` and `eap.error` when set; status error if the outcome is `error` |
| **One per layer** | `eap.layer`, `eap.stage`, `eap.action`, `eap.reasons`, `eap.failed` |
| **The model call** | From the OpenTelemetry GenAI conventions: `gen_ai.operation.name` (`chat`), `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.response.finish_reasons`, and `error.type` if the call failed; and `eap.attempts` |

- **Durations are exact; start times are worked out.** The trace records each layer's duration, and layers in a stage run one after another, so each span starts where the one before ended. No change to the contracts is needed. For a streamed reply, `post` layers really ran while the model streamed; their spans are placed after the model's, with their summed time. The alternative, live spans opened by the pipeline itself, is in [Patterns and trade-offs](#patterns-and-trade-offs).
- **The trace layer sees the layers before it,** not itself or `observability.audit`. It makes a random trace ID per request and puts it in the metadata, where the audit record copies it.
- **The model's name** is the one the provider reports, for both `gen_ai.request.model` and `gen_ai.response.model`: the client asks for a route, not a model, and the gateway chooses. `gen_ai.provider.name` is the gateway's target name.
- **The GenAI conventions are still at Development status**, and have moved to their own repository. The attribute names are set in one module ([trace.py](reference/src/eap_observability/trace.py)), checked against the conventions on 2026-12-11, so a rename is one change.
- **No content attributes, ever:** `gen_ai.input.messages`, `gen_ai.output.messages`, and `gen_ai.system_instructions` are never set. OpenTelemetry's own GenAI instrumentation leaves content out by default too; an application that installs extra instrumentation must keep it that way.
- **Sampling:** every request is traced. The spans are finished when they reach OpenTelemetry, so its SDK sampler doesn't apply; sample in the collector instead (tail sampling). The audit log is never sampled.

## Metrics

| Metric | Type | Labels |
|---|---|---|
| `eap.requests` | Counter | `tenant`, `outcome` |
| `eap.request.duration` | Histogram, ms | `outcome` |
| `eap.layer.decisions` | Counter | `layer`, `action`, `reason` |
| `eap.layer.duration` | Histogram, ms | `layer` |
| `eap.tokens` | Counter | `tenant`, `direction` (input, output) |
| `eap.cost` | Counter | `tenant`, `currency` |
| `eap.audit.failures` | Counter | `kind` (write, checkpoint) |

Labels are a fixed set, not whatever a layer passes. Never as labels: request IDs, callers, trace IDs, or any text, because each value creates a new series (cost and memory in the monitoring tool), and because a caller ID per series tracks people. Every label value is checked for the form of an ID or a code, as in the audit record; anything else becomes `not_recorded`. A decision with several reasons is counted once, under its first. The trace layer records all but `eap.audit.failures`, which the audit layer counts.

## Configuration

```yaml
# observability.yaml
observability:
  audit:
    chain_prefix: chatbot           # + the start time and a random part
    checkpoint:
      every_records: 1000
      every_seconds: 60
      key_env: EAP_AUDIT_KEY        # the NAME of the environment variable; never the key
```

```python
gate, trace, audit = load_layers(
    "observability.yaml", directory=".eap/audit", checkpoints=".eap/audit-checkpoints"
)
```

- **Where the log and the checkpoints go is code, not config,** as with FinOps' spend store: a config change can't send the audit log somewhere else. `checkpoints` is a folder (the stand-in) or a `CheckpointStore`. The span exporter and the metrics are passed in code too (`spans=`, `metrics=`); both default to memory.
- **Chain names** are the prefix, the start time in UTC, and a random part, such as `chatbot-20261211t090000z-a1b2c3`: lower case, because they are folder names too.
- **Unknown settings are errors**, and so is a missing or short key (under 32 bytes) at startup, so a typo can't turn signing off.
- **Checkpoints are checked when a record is written,** so a quiet service makes its next one with its next record; `close()` makes a last one when the service stops.
- **The demo** sets a key that lasts one run and ends with `verify`, so the reader sees the chain checked without any setup.
- **The OTLP endpoint** comes from OpenTelemetry's standard environment variables, not from this file.

## Patterns and trade-offs

| Pattern | How it works | Pros | Cons | Latency / cost |
|---|---|---|---|---|
| **Hash chain + signed checkpoints elsewhere** (this design) | Each record holds the previous hash; signed heads go to storage the host can't change | Detects any change up to the last checkpoint; works with any file or database | A key and a second store to run; records after the last checkpoint can vanish | A hash per record; a signature and a write per checkpoint |
| **Write-once storage only** | Records go straight to a WORM store | Records can't be changed at all | Per-record writes to object storage are slow and costly; deletion before the last write isn't shown | A network write per record, or batches that can be lost |
| **Hash chain only** | No checkpoints | Simple | Proves nothing against whoever can write the file | A hash per record |
| **Transparency log** | Records or heads go to an append-only Merkle log with inclusion proofs | Third parties can check; proven in certificate and software signing | Another service to run or trust | A network call per batch |
| **Write-ahead record** | An "opened" record in `pre` before the model call, a "closed" one in `finally` | No answer without a record | Twice the writes; a request with only "opened" needs explaining | A write in the request path before the model |
| **Live spans** | The pipeline opens spans as layers run | Exact start times; trace context reaches providers | Ties the pipeline to OpenTelemetry; spans must be closed on every path | An SDK call per layer |
| **Spans from the trace** (this design) | Built after the request from `context.trace` | No change to the pipeline; one place builds every attribute | Start times are worked out, not measured; no trace context sent to providers | Built once, in `finally` |

## Decision guide

- **Turn on the gate when** the rule is "no audit, no answer", as in regulated work. Leave it off when availability matters more, and watch `eap.audit.failures` instead.
- **Add a write-ahead record when** not even one request may be answered without a record.
- **Lower the checkpoint interval when** the records an attacker could delete unnoticed matter more than the writes; every checkpoint is a signature and a write.
- **Put checkpoints in write-once storage when** the audit log is evidence for someone outside the team, such as an auditor or a regulator. On the same host, they only catch mistakes.
- **Sign with a KMS or HSM key when** auditors must verify without being able to sign.
- **Sample traces when** volume costs too much; never sample the audit log.
- **Keep prompt and reply samples out of this layer.** If evaluation needs them, store them separately, with consent where needed, access control, a short retention, and sanitization first, and point to them by request ID.

## Failure behavior

| Case | Result |
|---|---|
| An audit write fails (disk full, no permission) | Flag (`layer_error`); `eap.audit.failures` counts it; the log is marked unhealthy, and the gate blocks new requests with `audit_unavailable`. Blocked requests still reach the audit layer in `finally`, so the first write that succeeds lifts the block |
| The checkpoint store or the signer is down | Records are still written and chained; the checkpoint is tried again at the next interval; counted. The gate blocks once no checkpoint has succeeded for three intervals, because records are then unprotected |
| The span exporter is down | Spans are dropped by the exporter's queue; the request isn't slowed. `observability.trace` itself only fails if building spans fails: flag (`layer_error`) |
| The process stops mid-write | The last line is incomplete; `verify` reports it as such, and the next start opens a new chain |
| The gate can't read the health | Block (`layer_error`), because the gate is `closed` |
| Two copies of the service | Two chains, verified separately |

A blocked request with `audit_unavailable` gets **503**: the service is unavailable, not a policy refusal, so the general 403 policy message would mislead. `audit_unavailable` becomes a shared name in `eap_contracts`, as `budget_exceeded` is, so the gateway's HTTP service maps it without depending on this package.

## Threat notes

Collected here on the design day. The [platform threat model](../../governance/threat-model.md) groups them with the other layers' notes and ranks the ones that matter most; a test keeps the two word for word the same.

| Threat | Where it applies | Mitigation in this layer | Remaining risk |
|---|---|---|---|
| Someone with access to the host edits or deletes audit records | Audit log | Hash chain; signed checkpoints in a store the host can't change | Records after the last checkpoint; **High** with the checkpoint store on the same host, as in the reference |
| Whoever can write the log recomputes the whole chain after a change | Audit log | Checkpoints signed with a key that isn't on the host's disk, checked by `verify` | An attacker in control of the host can sign new heads from then on |
| Prompts or replies reach traces through instrumentation libraries | Traces | Spans built from a fixed list of attributes; GenAI content attributes never set; a test sends marker text and checks it appears nowhere | Other instrumentation the application installs, with content capture turned on |
| Exception text with user data reaches the audit record or a span | Audit log, traces | The exception's type only, never its message | Libraries that log on their own |
| Audit writes fail and requests go on without records | Audit log | Failures counted; the gate blocks new requests until writes work | The request whose write failed was answered; a write-ahead record closes this |
| The audit gate stops all traffic | Gate | `closed` by choice for regulated work; `open` or off as a choice | Availability against evidence |
| Identifying or unbounded metric labels | Metrics | A fixed set of labels: tenant, layer, action, reason, outcome | Tenant names may themselves be sensitive |
| The trace backend becomes a second copy of request data, with other access rules and retention | Traces | IDs, codes, counts, and timings only | The backend's own access control and retention |
| A layer writes text into metadata that the record copies | Record builder | Only listed fields are copied, each checked for its form, as with FinOps' cost fields | A layer can still record a wrong decision |
| A clock change backdates or reorders records | Audit log | Order is the sequence number, not the time | Times shown to people are wrong |
| A request to erase a person's data meets a log that can't change | Audit log | IDs only, no names or contact data; if end-user IDs are added, record them pseudonymized with a key that can be deleted (designed, not built) | Needs legal review per deployment |

## Tooling landscape (as of 2026-12)

Public, verifiable facts only, checked on 2026-12-11. Tools here are options to compare or plug in, not endorsements.

| Tool | Type | Fits which pattern | Notes |
|---|---|---|---|
| [OpenTelemetry GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-spans/) | Open specification | Span attributes | Status: Development. `gen_ai.provider.name` is required on inference spans. The GenAI attributes have moved to their own [repository](https://github.com/open-telemetry/semantic-conventions-genai) |
| [OpenTelemetry Python GenAI utilities](https://pypi.org/project/opentelemetry-util-genai/) | Open source | Content capture rules | Message content isn't captured by default (`NO_CONTENT`); `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` turns it on |
| [Langfuse](https://langfuse.com/docs/open-source) | Open source, with enterprise features | A trace backend for LLM applications | MIT outside its `ee` folders, which need a license key; self-hosted with Docker Compose or Kubernetes. Its pages list some features, among them audit logs and data retention, as needing the enterprise license when self-hosted |
| [Arize Phoenix](https://arize.com/docs/phoenix/self-hosting/license) | Source-available (Elastic License 2.0) | A trace backend | Built on OpenTelemetry, with OpenInference instrumentation; self-hosting is free. ELv2 isn't an OSI open-source license |
| [OpenLLMetry](https://github.com/traceloop/openllmetry) | Open source (Apache-2.0) | Instrumentation for LLM libraries | OpenTelemetry-based. Check its setting for content in spans before installing it next to this layer |
| [Amazon S3 Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html) | Commercial | Checkpoint store, write-once | In compliance mode, a locked object version can't be overwritten or deleted by any user, including the account's root user, until its retention date. Needs versioning |
| [Azure immutable blob storage](https://learn.microsoft.com/azure/storage/blobs/immutable-storage-overview) | Commercial | Checkpoint store, write-once | Time-based retention from 1 to 146,000 days; a locked policy can't be deleted, and its period can only be extended |

## References

- [Pipeline](../../pipeline/README.md): stages, the `finally` stage, and fail modes; the [minimal audit step](../../pipeline/src/eap_pipeline/audit.py) this layer replaces
- [ADR-0002](../../adr/0002-shared-interface.md): why `finally` layers can't block
- [FinOps design](../eap_finops/design.md): the cost fields the record copies, and how they are checked
- [Platform threat model](../../governance/threat-model.md): LOG-05, the audit trail that can be changed, which this layer addresses; this layer's notes are LOG-06 to LOG-15 and AVL-07
- [OWASP Top 10 for LLM Applications](https://genai.owasp.org/llm-top-10/): logs support the response to every risk; LLM02:2025 Sensitive Information Disclosure applies to what logs hold. How every layer maps: [governance/owasp-llm-top-10.md](../../governance/owasp-llm-top-10.md)
