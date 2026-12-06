# 09 · Semantic Cache

**Maturity:** ⚪ Planned

> Reuses answers to similar prompts, kept separate per tenant.

## Problem

Without it, the same question asked many times costs a model call every time, and users wait for it. With a careless cache, one tenant gets another's answer, or a stale answer after the source changed.

## Where it sits

| | |
|---|---|
| **Where** | Not a layer: it wraps the `call` step (`ModelCall`), such as the AI Gateway |
| **Why there** | A hit must skip the model, which a layer can't do. Wrapping the call means it only sees sanitized text, and every `post` layer still checks a cached reply |
| **When it fails** | Call the model as if there were no cache |
| **Default timeout** | Part of the call's timeout |

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| What "similar" means | Exact text; embeddings with a similarity threshold |
| Which requests may be cached | None by default; per route or tenant; never answers with personal data |
| How entries expire | Time to live; when a source or prompt version changes |
| Where entries live | In memory; Redis; a vector database |

## Related layers

- [AI Gateway](../eap_gateway/): the cache wraps its call.
- [FinOps](../eap_finops/): a hit costs nothing, and should be metered as a hit.
- [Sanitization](../eap_sanitization/): the cache keys on tokenized text, so tokens must stay the same within a scope.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub (`CacheCall`, a `ModelCall`) and a test.
- **Next:** v0.5 or later.
