# 07 · Observability & Audit

**Maturity:** ⚪ Planned

> Traces, metrics, and a tamper-evident audit log for every request, without raw prompts.

## Problem

Without it, nobody can answer "why was this request blocked" or "which layer is slow" across many services, and an auditor can't trust a log file that anyone could edit. The pipeline's minimal audit step writes JSON lines to a local file; that is enough for a demo, not for an investigation.

## Where it sits

| | |
|---|---|
| **Stage** | `finally` |
| **Typical position** | Before `audit`, after `finops.meter` |
| **Default fail mode** | `open`: losing a trace must never cost a user their reply |
| **Default timeout** | 100 ms |

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| Trace format | OpenTelemetry spans per layer; vendor agents |
| Tamper evidence | Hash chain over records; write-once storage; both |
| What a record may hold | Codes, counts, timings, and IDs only, as today; never prompts or replies |
| Retention | Per tenant and per legal duty; erasure by request ID |

## Related layers

- The [pipeline's audit step](../../pipeline/src/eap_pipeline/audit.py) is the minimal version that runs today; this layer replaces it.
- [FinOps](../eap_finops/) writes the cost block that the audit record carries.
- [Evaluation](../eap_evaluation/) reads samples that this layer can point to.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub and a test, so the layer has a place in the code and its interface can be discussed. It isn't in any pipeline config.
- **Next:** design and code in v0.2, replacing the minimal audit step.
