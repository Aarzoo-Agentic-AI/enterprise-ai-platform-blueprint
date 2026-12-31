# ADR-0005: Tool calls in the shared contracts

- **Status:** Accepted
- **Date:** 2026-12-26

## Context

An agent asks a model, the model asks for tool calls, the agent runs them through the [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md), and the results go back to the model in the next request. Until now the contracts carried text only: a reply was a string, a `tool` message had no link to the call it answered, and a provider received messages only, so a model couldn't be told which tools it may call. The Tool Gateway's design listed the contract changes it needs; this ADR makes them, before the gateway's code (Days 24 and 25) and the agent solution (Day 26) depend on them. Three questions weren't settled by the design.

## Options considered

**1. How tool definitions reach the model**

| Option | Pros | Cons |
|---|---|---|
| **A. Per request, in `Context.tools`, passed to the provider** | The agent sends only the tools the Tool Gateway allows for this tenant and role, so the model is told about no others | Every provider's `complete` and `stream` take a new argument |
| B. Fixed per route in the gateway's config | No contract change for providers | Every caller on a route sees the same tools; can't be narrowed by role |

**2. Tool calls in a stream**

| Option | Pros | Cons |
|---|---|---|
| **A. Whole calls only: the provider assembles the pieces of a call's arguments** | Every layer sees whole arguments, once; no partial JSON to parse | A call arrives only when the model has finished writing it |
| B. Pieces as the vendor sends them | Closest to some vendors' streams | Every `post` layer must buffer and parse fragments, and a check could run on half an argument |

**3. Output checks on tool calls' arguments**

| Option | Pros | Cons |
|---|---|---|
| **A. Guardrails' output rules check them too, as `tool_call` parts** | A link that sends data out is caught in an e-mail tool's arguments as in a reply; one more check before the Tool Gateway | Harmless arguments can be flagged like harmless replies |
| B. Leave arguments to the Tool Gateway's own argument checks | One place for argument rules | The output rules' link and leak checks don't apply to what leaves through a tool |

## Decision

1A, 2A, and 3A.

**Types** ([tools.py](../contracts/src/eap_contracts/tools.py)):
- `ToolSpec`: a tool's `name`, `description`, and `input_schema`, a JSON Schema for an object. Names are `tool` or `server.tool`; a hosted adapter maps them to what its vendor accepts.
- `ToolCall`: an `id`, the tool's `name`, and `arguments`, a JSON object. `texts()` gives every string in the arguments, for text checks.
- `ToolResult`: the call's ID and the content, or `refused` with a shared reason code, never text.

**Where they go:**
- `Context.tools`: the tools the model is told about; empty for a request without tools.
- `Message.tool_calls` on assistant messages, and `Message.tool_call_id`, required on `tool` messages and only there.
- `Completion.tool_calls` and `StreamChunk.tool_calls`, whole calls only. `FinishReason` adds `tool_calls`.
- `Provider.complete(messages, tools=())` and `StreamingProvider.stream(messages, tools=())`. A provider that can't call tools raises `ProviderError("invalid")` when it gets some, as the hosted adapters do for now.
- `PipelineResult.tool_calls`: the calls, once every check has passed; none on a block or an error. The agent sends each one to the Tool Gateway, never straight to a tool.

**Shared refusal reasons** ([stages.py](../contracts/src/eap_contracts/stages.py)): `tool_not_allowed`, `arguments_invalid`, `approval_refused`, `approval_timeout`, `server_changed`, and `tool_limit`, in `TOOL_REFUSALS`.

**Streams.** The pipeline collects whole tool calls as they arrive. Before the streaming `post` layers' `flush`, it puts them on `context.response`, with empty content, so a layer checks them there; layers after the streaming ones get them on the whole response.

**What the layers do with them:**
- Sanitization replaces personal data in `tool` messages, as before. Detokenize restores the reply's text only: tool-call arguments keep their placeholders, and only the Tool Gateway restores values, into the arguments a tool lists.
- Guardrails reads `tool` messages as their own source, `tool`, instead of `document`; the classifier reads them by default, so nothing a config already does changes. The output rules check `tool_call` parts for the unsafe marker, a leaked system prompt, and links to hosts that aren't allowed; declines are looked for in the reply only. A reply with tool calls isn't the final answer, so the JSON schema isn't checked on it.
- The gateway passes the tools to every target it tries. In a stream, a first chunk with a tool call starts the reply, as text does, so no other model takes over after it.

## Consequences

- A breaking change, allowed before 1.0: every provider and test double takes `tools`, and a `tool` message without a `tool_call_id` is refused. `eap-contracts` goes to 0.3.0 with the v0.3.0 release.
- The HTTP service doesn't accept tools or tool messages yet; an agent calls the pipeline as a library.
- The hosted adapters refuse tools until each maps tool calls to its vendor's format, measured with the live check; the mock model calls tools from Day 26.
- Sanitization doesn't scan the arguments of earlier tool calls in the history. They came from the model, which saw only placeholders; an agent must send them back as the model made them, not with restored values.
- The audit record and the spans don't record tool calls yet; the Tool Gateway's own record per call comes on Day 24.

## Addendum: the vault's reader (2026-12-30)

The Tool Gateway restores values into the arguments a tool lists, so it reads the vault that Sanitization writes. Layers don't import each other, so `Scope`, a read-only `VaultReader` (`load(scope)`), and `PLACEHOLDER`, the form of a placeholder, move into `eap_contracts`. Sanitization's `Vault` extends `VaultReader` with `put` and `delete`, and Sanitization still exports `Scope`, so nothing that uses it changes. The other option, a copy of the interface in the gateway, would need a cast wherever a solution passes Sanitization's vault to it. Not a breaking change.
