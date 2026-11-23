# Contracts

The shared interfaces every layer implements (package `eap-contracts`, import `eap_contracts`):

- **Context:** the request or response passing through the pipeline, plus findings from earlier layers.
- **Decision:** `allow`, `block`, `transform`, or `flag`, with reasons and latency.
- **Layer:** a name, stage, fail mode, timeout, and an async `process` method, plus optional streaming hooks.

Layers depend only on these contracts, never on each other.

**Status:** planned for Day 3, with the design recorded in ADR-0002 (interface and runtime rules) and ADR-0004 (streaming).
