# 07 · Observability & Audit

**Maturity:** 🟢 Reference

> Traces, metrics, and a tamper-evident audit log for every request, without raw prompts.

## Problem

Without it, nobody can answer "why was this request blocked" or "which layer is slow" across many services, and an auditor can't trust a log file that anyone with access to the host could edit. The pipeline's minimal audit step writes JSON lines to a local file; that is enough for a demo, not for an investigation. And the usual way to debug, logging the prompt, turns the log into the most sensitive store the platform has.

## How it works

| | Example (synthetic) | Result |
|---|---|---|
| A request is blocked by guardrails | Prompt injection | One audit record with the decisions, reasons, and finding counts, chained to the record before it; spans per layer; `eap.layer.decisions` counts the block |
| Someone edits record 42 in the log | `"outcome": "allowed"` | `verify` reports that record 42's hash doesn't match |
| Someone rewrites the log from record 42 on, hashes included | | `verify` reports that the stored checkpoint for record 1000 doesn't match |
| The disk is full | The audit write fails | The request was answered and flagged; the gate blocks the next requests with 503 until a write succeeds |
| A prompt contains a name | | It appears in no record, span, or metric: none of them copy text |

## Where it sits in the pipeline

The package provides three layers:

| | `observability.audit_gate` | `observability.trace` | `observability.audit` |
|---|---|---|---|
| **Stage** | `pre`, first | `finally` | `finally`, last |
| **Default fail mode** | `closed` | `open` | `open` (a `finally` layer can't block) |
| **Default timeout** | 50 ms | 100 ms | 1000 ms |
| **Role** | Blocks while the audit log can't be written | Spans and metrics from the request's trace | The hash-chained audit record |

## Key decisions

| Decision | Choice | Why | Alternatives |
|---|---|---|---|
| Tamper evidence | Hash chain, plus signed checkpoints kept out of the host's reach | A chain alone proves nothing against whoever can write the file | Write-once storage for every record; a transparency log |
| Signing in the reference | HMAC-SHA256, key from an environment variable | Runs offline with the standard library | An asymmetric KMS or HSM key (production) |
| What a record holds | IDs, codes, counts, and timings, copied from an allowlist | A new field can't leak until it's added on purpose | Remove known-sensitive fields (a denylist) |
| Order of records | A sequence number per chain | Clocks jump | Timestamps |
| Several copies of the service | One chain each | No copy waits for another | One shared chain, with a lock |
| Failed audit write | The next requests are blocked, if the gate is on | "No audit, no answer" for regulated work | Count and alert only; a write-ahead record |
| Traces | Built after the request from the pipeline's trace, with OpenTelemetry GenAI attribute names | No change to the pipeline; one place sets every attribute | Live spans opened by the pipeline |
| Content in spans | Never | Traces go to tools with their own access and retention | Opt-in capture |

The reasons and trade-offs are in [design.md](design.md).

## What it can't do

**It shows changes; it doesn't prevent them.** Records after the last checkpoint can be deleted unnoticed, and in the reference the checkpoints sit on the same host, so they only catch mistakes. Evidence for an auditor needs write-once storage and a key in a KMS. See [Limits](checklist.md#risks-and-limits).

## Measured numbers

In the [regulated chatbot](../../solutions/regulated-chatbot/), with a mock model that answers at once ([details](../../benchmarks/results/layers.md)):

| Layer | p50 | p95 |
|---|---|---|
| `observability.audit_gate` | 0.05 ms | 0.12 ms |
| `observability.trace`, spans and metrics in memory | 0.19 ms | 0.43 ms |
| `observability.audit`, the hash-chained record | 0.51 ms | 1.02 ms |

About 0.75 ms per allowed request in all; the checklist's target was 2 ms at p95. Checkpoints come every 1000 records, so a run of 3,300 requests made three. An OpenTelemetry exporter adds its own work in the background. One computer, one request at a time; compare the order of magnitude only.

What the tests show:

| Tested | Result |
|---|---|
| A record edited, deleted, inserted, or moved; records deleted from the end, up to a checkpoint | `verify` reports each one, with the record where the chain breaks |
| The whole chain rewritten with every hash recomputed | Found by the signed checkpoints, as designed; records after the last checkpoint are reported as unprotected, not as safe |
| Marker text in the prompt, the caller, metadata, findings, reasons, and an exception | Appears in no audit record, span, or metric, nor in what OpenTelemetry exports |
| 400 records from 8 threads | One unbroken chain |
| A failed write | The request is answered and flagged; the next ones are blocked with 503 until a write succeeds; `eap.audit.failures` counts it |

## Use it

```python
from eap_observability import load_layers

gate, trace, audit = load_layers(
    "observability.yaml", directory=".eap/audit", checkpoints=".eap/audit-checkpoints"
)  # the signing key from the environment variable the file names
# In the pipeline config: the gate first in `pre`; trace, then audit, last in `finally`.
...
audit.writer.close()  # when the service stops: the last checkpoint
```

```
python -m eap_observability verify .eap/audit --checkpoints .eap/audit-checkpoints
```

It exits with 1 if a chain is broken. `--chain NAME` checks chosen chains only, for example those signed with one key; a chain named and not found fails too.

Spans and metrics stay in memory by default. For a trace backend, install the extra (`uv sync --extra otel`) and pass `spans=OtelSpans(...)` and `metrics=OtelMetrics(...)` from [otel.py](reference/src/eap_observability/otel.py). The [regulated chatbot](../../solutions/regulated-chatbot/) wires all three layers.

## Related layers

- The [pipeline's audit step](../../pipeline/src/eap_pipeline/audit.py) is the minimal version from v0.1; this layer replaces it in the reference solution.
- [FinOps](../eap_finops/) writes the cost block that the audit record carries.
- [Evaluation](../eap_evaluation/) reads samples that this layer can point to by request ID.

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | The record, tamper evidence, traces, metrics, configuration, patterns, decision guide, failure behavior, threat notes, tooling |
| [extension-points.md](extension-points.md) | Sinks, checkpoint stores, signers, exporters, with the worked example: checkpoints in write-once storage |
| [checklist.md](checklist.md) | Targets, risks and limits, anti-patterns, production readiness |
| [reference/](reference/) | The audit log, checkpoints, `verify`, the gate, spans, metrics, and the OpenTelemetry adapters, with tests; an [example config](reference/examples/observability.yaml) |

## Status and roadmap

- **Now:** the hash-chained audit log with signed checkpoints, `verify`, and the gate; spans and metrics, with OpenTelemetry as an optional extra; all three in the reference solution, measured.
- **Later:** a write-ahead record, an asymmetric signer, write-once checkpoint stores, and pseudonymized end-user IDs.
