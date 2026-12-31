# Contracts

The shared interfaces every layer implements: package `eap-contracts`, import `eap_contracts`. Layers depend on this package and on no other layer. The rules behind it are in [ADR-0002](../adr/0002-shared-interface.md), [ADR-0004](../adr/0004-streaming.md), and [ADR-0005](../adr/0005-tool-calls.md).

| Name | What it is |
|---|---|
| `Context` | One request as it moves through the pipeline: tenant, messages, the tools the model may call, response, usage, findings, trace, outcome |
| `Decision` / `Action` | A layer's verdict: `allow`, `flag`, `transform`, or `block`, with reason codes |
| `Layer` | The interface: `name`, `stage`, `fail_mode`, `timeout_ms`, `process(context)` |
| `StreamingLayer` | Optional, for `post` layers: `process_chunk` and `flush` |
| `Finding` | Something a layer noticed: kind, label, count, score; never raw content |
| `ModelCall`, `Provider`, `Completion` | The `call` step, one model provider, and a full reply with its tool calls and token usage |
| `FinishReason` | Why a reply ended: `stop`, `length` if a limit cut it off, or `tool_calls` |
| `ToolSpec`, `ToolCall`, `ToolResult` | A tool the model is told about, a call it asked for, and the call's result or refusal code |
| `TOOL_REFUSALS` | The shared reasons a tool call is refused, such as `tool_not_allowed` |
| `Scope`, `VaultReader`, `PLACEHOLDER` | Who may see a placeholder's value, how to read values back, and the form placeholders have: shared by Sanitization and the Tool Gateway |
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

Version `0.2.0`, following semver. Breaking changes need an ADR: the tool-call changes in ADR-0005 come with `0.3.0`.
