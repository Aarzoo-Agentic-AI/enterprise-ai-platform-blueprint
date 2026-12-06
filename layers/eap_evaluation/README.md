# 06 · Evaluation

**Maturity:** ⚪ Planned

> Measures answer quality: test suites before a release, and sampled checks of live traffic.

## Problem

Without it, a new model, prompt, or route is released on a feeling. Answers can get worse, or refusals more frequent, and nobody notices until users complain. The layers' own benchmarks measure detectors, not whether answers are right.

## Where it sits

| | |
|---|---|
| **Stage** | `finally` (sampling only; checks run later, outside the request) |
| **Typical position** | With the other `finally` layers |
| **Default fail mode** | `open`: a missed sample must never cost a user their reply |
| **Default timeout** | 50 ms |

Test suites before a release run outside the pipeline, against it, like [Red Teaming](../eap_redteam/).

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| How answers are judged | Exact checks; a judge model; people, on a sample |
| What is kept for checks | Only sanitized text, as the model saw it; nothing for some tenants |
| When a release is stopped | A drop past a set threshold on a fixed suite |
| Tools to wrap | Open-source eval frameworks; a provider's eval service |

## Related layers

- [Observability & Audit](../eap_observability/) records what happened; Evaluation judges whether it was good.
- [Prompt Registry](../eap_prompts/) versions are what a suite compares.
- [FinOps](../eap_finops/): a judge model costs money too, and should be metered.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub and a test, so the layer has a place in the code and its interface can be discussed. It isn't in any pipeline config.
- **Next:** design and code in v0.2, with Observability & Audit.
