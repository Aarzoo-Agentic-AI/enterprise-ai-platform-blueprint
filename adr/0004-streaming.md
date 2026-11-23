# ADR-0004: Streaming

- **Status:** Accepted
- **Date:** 2026-11-22

## Context

Users expect replies to stream. But `post` layers (output guardrails, detokenize) were designed for a complete reply, and streaming breaks that in three ways: an unsafe phrase or a placeholder can be split across chunks, some checks (such as an output schema) need the whole reply, and text already sent to the user can't be taken back. These rules must be in the contracts from the start, or adding streaming later means reworking every `post` layer.

## Options considered

| Option | Pros | Cons |
|---|---|---|
| A. No streaming: always buffer the full reply | Simplest; every check sees everything | Slow for users; loses a key feature |
| **B. Opt-in streaming per layer, buffering for the rest** | Fast where layers support it, still correct where they don't | Two code paths per streaming layer |
| C. Stream everything; layers must handle chunks | Fastest | Unsafe for checks that need the full reply |

## Decision

**Streaming is opt-in per layer.** A `post` layer streams by implementing `StreamingLayer` ([contracts/](../contracts/)):
- `process_chunk(context, chunk) -> (text, decision)` returns the text to pass on. It may be shorter than the chunk if the layer holds some back.
- `flush(context) -> (text, decision)` is called once when the stream ends and returns anything still held back.

**Layers that don't implement it get the full reply.** From the first such layer onward in the `post` stage, the pipeline buffers the stream and calls `process` with the complete response. So put non-streaming `post` layers last, or the user sees no streaming.

**Detokenize holds back a few characters** at the end of each chunk, so a placeholder split across chunks (`<PERS` + `ON_1>`) is restored whole.

**Output guardrails check a sliding window** of recent text, not single chunks, so a phrase split across chunks is still caught.

**A `block` from `process_chunk` or `flush` stops the stream.** The pipeline sends the configured policy message and ends the response.

**Text already sent can't be recalled.** A layer that must prevent output from ever reaching the user holds back text until it has checked it, which adds delay. How much each guardrail holds back is decided in its design (Day 9).

**The `finally` stage runs after the stream ends,** including when the client disconnects. Token usage is taken from the provider's final stream event.

## Consequences

- Streaming layers implement two extra methods; non-streaming layers need nothing.
- The order of `post` layers affects latency, which the pipeline docs must point out.
- Hold-back windows trade a little delay for safety; that trade-off is stated per layer.
- The mock provider streams, so all of this is tested offline.
