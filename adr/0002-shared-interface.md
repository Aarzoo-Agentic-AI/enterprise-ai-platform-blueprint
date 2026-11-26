# ADR-0002: Shared interface and runtime rules

- **Status:** Accepted
- **Date:** 2026-11-22 (model call and runner details added 2026-11-23)

## Context

Layers must be independent and swappable, yet combine into one predictable pipeline. That needs one small interface, plus clear rules for how decisions combine and what happens when a layer fails. If these rules are vague, every layer invents its own, and the contracts get reworked later.

## Options considered

| Option | Pros | Cons |
|---|---|---|
| **A. One interface: a layer takes a context and returns it with a decision** | One pipeline runner, one way to test and to write plug-ins | Every layer must fit one shape |
| B. Middleware chain (each layer calls the next) | Familiar from web frameworks | Layers control the flow, so timeouts, fail modes, and the `finally` stage can't be guaranteed |
| C. Event bus (layers subscribe to events) | Very flexible | Ordering and blocking are hard to reason about and to audit |

## Decision

The interface lives in `eap_contracts` ([contracts/](../contracts/)).

**Types**
- `Context`: request ID, tenant ID, principal, messages, response, token usage, findings, trace, outcome, and metadata.
- `Decision`: an `Action` (`allow`, `flag`, `transform`, `block`) with reason codes. The pipeline fills in `latency_ms`.
- `Layer`: `name`, `stage`, `fail_mode`, `timeout_ms`, and `process(context) -> (context, decision)`.

**Stages.** A layer runs in exactly one stage: `pre`, `post`, or `finally`. The model call is the AI Gateway's job, not a layer stage. A package that works in two stages provides one layer per stage; for example, Sanitization provides `sanitization` (`pre`) and `sanitization.detokenize` (`post`).

**Async first.** `process` may be `async def` (preferred) or a plain `def`; the pipeline runs plain functions in a worker thread.

**How decisions combine.**
- Precedence is `block` > `transform` > `flag` > `allow`; the request's overall action is the strongest one recorded.
- The first `block` in `pre` or `post` stops that stage; nothing after it runs except `finally`.
- `transform` means the layer changed the context, which the next layer receives.
- `flag` records something without changing anything.

**Errors and timeouts.** The pipeline runner, not the layer, enforces `timeout_ms` and catches exceptions, then applies the layer's fail mode:
- `closed`: the result is `block` with reason `layer_error` or `layer_timeout`.
- `open`: the result is `flag` with the same reason, and the request continues.
- Defaults: guardrails and sanitization fail closed; metering and audit fail open.

**The `finally` stage** runs on every path: allowed, blocked, or error. The pipeline sets `context.outcome` before it runs: `allowed`, `blocked` (a layer blocked, including by failing closed, or the model refused), or `error` (the model call failed with no fallback left). A cancelled request (for example, the client disconnects) ends as `error`. `finally` layers record; a `block` from them is ignored and traced as `flag`.

**The pipeline owns the trace.** It appends a `LayerResult` for every layer run. Layers add `Finding`s. A layer can't change the trace, outcome, request ID, or tenant ID, and the reply is fixed before `finally` starts.

**Each layer works on its own copy of the context.** The copy is adopted only if the layer succeeds, so a layer that fails or times out leaves nothing half-changed.

**The model call.** A `ModelCall` gets the context and returns a `Completion`; the AI Gateway is one. A `Provider` gets only the messages, and reports a failure as a `ProviderError` with a kind, never its own error text. A reply says why it ended (`finish_reason`), so one that was cut off is visible in the context and the audit log. The pipeline applies a call timeout. A failed call ends the request as `error`, with `model_error`, `model_timeout`, or `no_response` (a `post` layer removed the reply). A refusal, a `ProviderError` of kind `refused`, ends it as `blocked`, with `model_refused`: it is the model's own rule, not an outage, so the client gets the block message and error alerts don't count it.

**Findings and reasons never contain raw content:** types, labels, counts, and scores only, because they go to the audit log.

**Versioning.** `eap-contracts` follows semver from `0.1.0`. A breaking change needs a new ADR and, while below `1.0`, a minor version bump.

## Consequences

- One pipeline runner (Day 4) can run any layer, and one test pattern fits every layer.
- A plain-`def` layer that times out can't be stopped: its thread keeps running in the background, although the pipeline applies the fail mode and moves on. Long-running layers should be `async`.
- Layers that need two stages are split into two small classes in one package.
- Copying the context for each layer costs a little time, and values in `metadata` must be copyable.
- Splitting `layer_error` and `layer_timeout` lets operators tell slow layers from broken ones.
