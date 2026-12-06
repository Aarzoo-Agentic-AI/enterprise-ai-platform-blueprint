# 03 · Sanitization & Tokenization

**Maturity:** 🟢 Reference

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
| Tokens inside links | Not restored | A link could send the value to an attacker | Restore everywhere |

The reasons and trade-offs are in [design.md](design.md).

## What it can't do

**No detector finds everything.** Regex in particular misses most names and addresses. Treat this layer as one protection among several, and never as proof that no personal data is sent. See [Limits](checklist.md#risks-and-limits).

## Measured numbers

The regex detector on 62 synthetic prompts, with no tuning after the first run. [All results](../../benchmarks/results/sanitization.md), [scoring rules](../../benchmarks/README.md#how-sanitization-is-scored), [limits](../../benchmarks/DATASETS.md#synthetic-pii-prompts).

| Data | Fully hidden (recall) |
|---|---|
| Cards, IBANs, IP addresses, US Social Security numbers | 20 of 20 |
| Emails | 17 of 19 |
| Phone numbers | 10 of 11 |
| Dates of birth | 4 of 6 |
| **Names** | **5 of 30** |
| **Addresses** | **0 of 7** |
| **All** | **56 of 93 (60%)** |

56 of 58 findings were right (97%). **Use regex alone only for fixed formats.** For names and addresses, add another detector.

**Regex and Presidio** on 300 documents of the public [Gretel](../../benchmarks/DATASETS.md#gretel-pii-masking-english) dataset, which this repo's author didn't write, with the settings in [presidio.yaml](reference/examples/presidio.yaml). Run once, with no tuning. [All results](../../benchmarks/results/sanitization.md#regex-and-presidio-side-by-side).

| Data | Regex | Presidio | Both |
|---|---|---|---|
| **Names** | 23 of 191 | 164 of 191 | 164 of 191 |
| Emails, IP addresses, US Social Security numbers | 194 of 194 | 194 of 194 | 194 of 194 |
| Card numbers | 25 of 40 | 23 of 40 | 25 of 40 |
| Phone numbers | 23 of 56 | 19 of 56 | 34 of 56 |
| Dates of birth | 114 of 165 | 0 of 165 | 114 of 165 |
| **Addresses** | 0 of 79 | 2 of 79 | 2 of 79 |
| **All** | **379 of 725 (52%)** | **402 of 725 (55%)** | **533 of 725 (74%)** |
| Findings that were right | 98% | 89% | 91% |
| Time per text (p50 / p95) | 0.37 / 0.75 ms | 21.63 / 52.06 ms | 19.75 / 45.35 ms |

**Use both.** Presidio finds names; regex finds dates of birth and the formats Presidio skips. On the synthetic prompts, both together hid 76 of 93 values (82%). **Neither hides addresses:** Presidio marks the street or the city, which leaves the rest of the address. The 14 card numbers that fail the Luhn check were missed by every detector, on purpose. About 1 value in 4 still got through: this layer reduces what is sent, and doesn't stop it.

## Use it

```python
from eap_sanitization import load_layers

sanitize, detokenize = load_layers("sanitization.yaml")
pipeline = Pipeline(config, layers=[sanitize, ..., detokenize], call=gateway)
```

See it run with `uv run tasks.py demo`. The example settings are in [reference/examples/](reference/examples/).

To add Presidio, which finds names and places, install its extra and use [presidio.yaml](reference/examples/presidio.yaml). The extra installs a 425 MB spaCy model, and each process that loads it uses about 700 MB of memory.

```
uv sync --all-packages --extra presidio
```

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | Components, data flow, patterns and trade-offs, decision guide, threat notes, tooling landscape |
| [extension-points.md](extension-points.md) | How to plug in your own detector or vault, with one worked example |
| [checklist.md](checklist.md) | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| [reference/](reference/) | Code, config, examples, and tests. Presidio works as an optional extra; AWS and Azure are stubs |

## Status and roadmap

- **Now:** both layers work in the pipeline, with the regex detector, tokens, mask and redact, an in-memory vault, and restoring in whole and streamed replies. The Presidio detector works as an optional extra. AWS and Azure are stubs.
- **Next, for v0.1:** Presidio compared with regex on a public dataset.
- **Later (v0.2):** working AWS and Azure adapters.
