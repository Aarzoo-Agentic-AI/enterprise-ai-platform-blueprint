# 10 · Prompt Registry

**Maturity:** ⚪ Planned

> Versioned prompt templates, reviewed like code, with A/B tests.

## Problem

Without it, system prompts are strings in application code. Changing one needs a release, nobody knows which version produced an answer, and a bad edit can't be rolled back quickly.

## Where it sits

| | |
|---|---|
| **Stage** | `pre` |
| **Typical position** | Early, before Sanitization, so the template's text is checked too |
| **Default fail mode** | `closed`: without the approved prompt, the model would get an unreviewed one |
| **Default timeout** | 50 ms |

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| Where templates live | In git, reviewed by pull request; a prompt service |
| How a version is chosen | Pinned per route; A/B split per tenant |
| What the audit record holds | Template name and version, never the filled text |
| Tools to wrap | Open-source prompt managers; a provider's prompt management |

## Related layers

- [Evaluation](../eap_evaluation/) compares versions before one is released.
- [Guardrails](../eap_guardrails/) checks replies for system prompt leaks, so it needs to know the prompt.
- [Validation](../eap_validation/) could take the expected output schema from the template.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub and a test, so the layer has a place in the code and its interface can be discussed. It isn't in any pipeline config.
- **Next:** v0.5 or later.
