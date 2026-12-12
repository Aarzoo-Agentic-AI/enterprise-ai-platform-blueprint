# 12 · Agent / Tool Gateway

**Maturity:** ⚪ Planned

> Controls which tools an agent may call, with which arguments, and where they run.

## Problem

Without it, an agent can call any tool it was given with any arguments the model writes. A prompt injection in a web page or email can then send data out, delete records, or spend money, with the agent's permissions. Text checks alone don't stop that.

## Where it sits

| | |
|---|---|
| **Where** | Not a pipeline layer: between an agent and its tools. Every tool call goes through it |
| **Why there** | The pipeline checks text to and from the model; tool calls are actions, and need their own checks |
| **When it fails** | Refuse the call; the agent gets a refusal it can report |
| **v0.1** | The pipeline handles text only, with no tools |

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| What is allowed | Allowlists per role and tenant; per-tool argument rules |
| Which calls need a person | None; calls that change or send data; above a cost |
| Where tools run | In the process; a sandbox; a separate service |
| MCP servers | Allowlisted servers only, with pinned versions |

## Related layers

- [Guardrails](../eap_guardrails/) checks tool results for injected instructions before the model reads them.
- [Identity & Access](../eap_identity/) says whose behalf the agent acts on.
- [Sanitization](../eap_sanitization/): data restored in a reply must not flow into tool arguments.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub (`ToolGateway`, with an allowlist stub) and a test.
- **Next:** design in v0.2, with MCP; code in v0.3, with an agentic reference solution.
