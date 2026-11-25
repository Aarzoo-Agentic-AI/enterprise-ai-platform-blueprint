# ADR-0004: Streaming

- **Status:** Accepted
- **Date:** 2026-11-22 (runner details added 2026-11-23)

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

**A `block` from `process_chunk` or `flush` stops the stream.** The pipeline sends the configured policy message, stops the model, and ends the response. A `closed` layer that fails does the same.

**A layer that fails open is skipped for the rest of the stream.** The pipeline first calls its `flush` with the state from before the failure, so text it held back isn't lost, then passes the remaining text unchanged.

**Layers keep their held-back text in the context** (`metadata[layer name]`), because layers are shared between requests. The trace gets one entry per layer per stream.

**Text already sent can't be recalled.** A layer that must prevent output from ever reaching the user holds back text until it has checked it, which adds delay. How much each guardrail holds back is decided in its design (Day 9).

**The `finally` stage runs after the stream ends,** including when the client disconnects. Token usage is the last total the provider sent. Providers send it as early as they can, because a stream that is stopped early never reaches its final event; the run is then marked `stream_complete: false`.

**The outcome is visible while streaming.** It is set before the configured message is sent, so a caller such as an HTTP service can still choose its status, or mark the stream.

**The last chunk says why the reply ended** (`finish_reason`). A stream without it that ends normally counts as `stop`.

**The model's time limit covers waiting for the model only,** not the time the layers or the client take.

## Consequences

- Streaming layers implement two extra methods; non-streaming layers need nothing.
- The order of `post` layers affects latency, which the pipeline docs must point out.
- Hold-back windows trade a little delay for safety; that trade-off is stated per layer.
- The mock provider streams, so all of this is tested offline.
