# 03 · Sanitization & Tokenization

**Maturity:** ⚪ Planned (design complete; code not built yet)

> Finds personal data in prompts, hides it from the model, and restores it in the reply.

## Problem

People paste personal data into prompts: names, emails, account numbers. Without this layer, all of it reaches the model provider, and often its logs. For example, a support chatbot sends "I'm Jane Doe, jane.doe@example.com, why was I charged $40?" to a vendor that was never approved to hold customer data.

## How it works

| | Text |
|---|---|
| Customer writes | `I'm Jane Doe, jane.doe@example.com. Why was I charged $40?` |
| Model sees | `I'm <PERSON_1>, <EMAIL_1>. Why was I charged $40?` |
| Model replies | `Hello <PERSON_1>, I'll send the details to <EMAIL_1>.` |
| Customer gets | `Hello Jane Doe, I'll send the details to jane.doe@example.com.` |

## Where it sits in the pipeline

The package provides two layers that share one vault:

| | `sanitization` | `sanitization.detokenize` |
|---|---|---|
| **Stage** | `pre` | `post` (supports streaming) |
| **Typical position** | Before anything that sends text out, including model-based guardrails | After the output guardrails |
| **Default fail mode** | `closed`: refusing a request is safer than sending it unprotected | `closed` |
| **Default timeout** | 200 ms with local regex; more for Presidio or cloud detectors | 200 ms |

## Key decisions

| Decision | Choice | Why | Alternatives |
|---|---|---|---|
| How data is found | Detectors chosen in a config file | Teams have different tools and rules | One built-in detector |
| Default detector | Regex with checksums | Offline, fast, no account | Presidio, AWS, Azure |
| What replaces it | Reversible tokens such as `<PERSON_1>` | The reply stays useful | Mask, redact |
| How long a token lasts | One request by default; one session as an option | Least data kept | Per tenant |
| A detector fails | Block the request | No silent drop to weaker protection | Continue with the rest |

The reasons and trade-offs are in [design.md](design.md).

## What it can't do

**No detector finds everything.** Regex in particular misses most names and addresses. Treat this layer as one protection among several, and never as proof that no personal data is sent. See [Limits](checklist.md#risks-and-limits).

## Measured numbers

Not measured yet. Precision and recall per data type come with the code. The [datasets](../../benchmarks/DATASETS.md) and [scoring rules](../../benchmarks/README.md#how-sanitization-is-scored) are ready.

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | Components, data flow, patterns and trade-offs, decision guide, threat notes, tooling landscape |
| [extension-points.md](extension-points.md) | How to plug in your own detector or vault, with one worked example |
| [checklist.md](checklist.md) | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| [reference/](reference/) | Interface stub; the working code comes next |

## Status and roadmap

- **Now:** design complete; the code is a stub and isn't connected to the pipeline.
- **Next:** regex detector, tokens, in-memory vault, streaming-safe detokenize, config file, stubs for AWS and Azure, tests, and measured accuracy on synthetic data.
- **Then, for v0.1:** Presidio adapter, compared with regex on a public dataset.
- **Later (v0.2):** working AWS and Azure adapters.
