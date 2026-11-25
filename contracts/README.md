# Contracts

The shared interfaces every layer implements: package `eap-contracts`, import `eap_contracts`. Layers depend on this package and on no other layer. The rules behind it are in [ADR-0002](../adr/0002-shared-interface.md) and [ADR-0004](../adr/0004-streaming.md).

| Name | What it is |
|---|---|
| `Context` | One request as it moves through the pipeline: tenant, messages, response, usage, findings, trace, outcome |
| `Decision` / `Action` | A layer's verdict: `allow`, `flag`, `transform`, or `block`, with reason codes |
| `Layer` | The interface: `name`, `stage`, `fail_mode`, `timeout_ms`, `process(context)` |
| `StreamingLayer` | Optional, for `post` layers: `process_chunk` and `flush` |
| `Finding` | Something a layer noticed: kind, label, count, score; never raw content |
| `ModelCall`, `Provider`, `Completion` | The `call` step, one model provider, and a full reply with its token usage |
| `FinishReason` | Why a reply ended: `stop`, or `length` if a limit cut it off |
| `ProviderError` | A provider's failure by kind, such as `unavailable` or `refused`; never its text |
| `StreamingCall`, `StreamingProvider`, `StreamChunk` | Optional: the same for streamed replies |
| `Stage`, `FailMode`, `Outcome` | `pre` / `post` / `finally`; `open` / `closed`; `allowed` / `blocked` / `error` |
| `strongest()` | Combines actions by precedence: block > transform > flag > allow |

## A minimal layer

```python
from eap_contracts import Context, Decision, FailMode, Stage


class ShoutingCheck:
    name: str = "shouting_check"
    stage: Stage = "pre"
    fail_mode: FailMode = "open"
    timeout_ms: int = 50

    async def process(self, context: Context) -> tuple[Context, Decision]:
        text = context.messages[-1].content
        if text.isupper():
            context.add_finding(self.name, kind="style", label="all_caps")
            return context, Decision.flag("all_caps")
        return context, Decision.allow()
```

Version `0.1.0`, following semver. Breaking changes need an ADR.
