# 02 · Validation

**Maturity:** ⚪ Planned

> Checks the shape and size of requests and replies: schemas, lengths, and token limits.

## Problem

Without it, a request that is too long, malformed, or in the wrong format reaches every other layer and the model. Detectors slow down on huge inputs, the model call fails late and costs money, and an application that expects JSON gets free text and breaks.

## Where it sits

| | |
|---|---|
| **Stage** | `pre` (`validation`), and `post` (`validation.output`) |
| **Typical position** | Right after `gateway.admit` in `pre`; last in `post` |
| **Default fail mode** | `closed`: an unchecked request may be too large or malformed for the layers after it |
| **Default timeout** | 50 ms |

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| How size is limited | Characters; tokens counted with the model's tokenizer; both |
| Where output schemas come from | Named in the config and picked by the request, as Guardrails does today; the prompt template (Prompt Registry); the route |
| A reply that fails its schema | Block; ask the model once more; return it flagged |
| Tools to wrap | Pydantic, JSON Schema, a provider's structured-output mode |

## Related layers

- [Sanitization](../eap_sanitization/) has its own `max_chars` limit today; Validation would set one limit for every layer.
- [Guardrails](../eap_guardrails/) already checks a reply against a JSON schema the request names (`schema_mismatch`). The design must decide whether that check moves here, so shape and size are checked in one place.
- [Prompt Registry](../eap_prompts/) could hold the expected schema with each template.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub and a test, so the layer has a place in the code and its interface can be discussed. It isn't in any pipeline config.
- **Next:** design and code in v0.3, with the Policy Engine.
