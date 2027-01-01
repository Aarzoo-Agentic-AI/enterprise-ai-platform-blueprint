# 12 · Agent / Tool Gateway

**Maturity:** 🟢 Reference. Tools in the process and from pinned MCP servers are checked, approved, and recorded, with real values only where a tool lists them; the time a call adds is measured. An agentic reference solution comes next, in v0.3.

> Controls which tools an agent may call, with which arguments, and where they run.

## Problem

Without it, an agent can call any tool it was given with any arguments the model writes. A prompt injection in a web page or email can then send data out, delete records, or spend money, with the agent's permissions. Text checks alone don't stop that.

## How it works

The first five rows run in [reference/](reference/), and the last one in the pipeline. Every example is synthetic.

| | Example | Result |
|---|---|---|
| A role calls a tool it isn't allowed | `support-agent` calls `mail.send` | Refused with `tool_not_allowed`, the same as for a tool that doesn't exist |
| The model writes an argument the rules don't allow | `mail.send` to a host not listed | Refused with `arguments_invalid` and the rule's name, never the value |
| A call sends data out | `mail.send`, allowed and valid | Waits for a person; no answer in time is no |
| A tool needs the real value behind a placeholder | `crm.find_customer` with `email: <EMAIL_1>` | The address restored from the user's own scope, for that argument only |
| An MCP server changes its tools after review | A new description | The server's tools refused with `server_changed` until the list is reviewed and pinned again |
| A tool result holds injected instructions | A web page | Passed back as a `tool` message, checked by Guardrails as its own source before the model reads it |

## Where it sits

| | |
|---|---|
| **Where** | Not a pipeline layer: between an agent and its tools. The agent's runtime sends every tool call through it |
| **Why there** | The pipeline checks text to and from the model; tool calls are actions, and need their own checks |
| **When it fails** | Closed: the call doesn't run, and the agent gets a refusal code it can report |
| **Today** | The pipeline carries tool calls ([ADR-0005](../../adr/0005-tool-calls.md)); the gateway runs tools in the process and from pinned MCP servers over stdio, with allowlists, argument checks, limits, approval, real values only in listed arguments, and an audit record per call. It adds under 0.5 ms a call at p95 ([benchmark](../../benchmarks/results/tools.md)). No reference solution uses it yet |

## Key decisions

| Decision | Choice | Why | Alternatives |
|---|---|---|---|
| What is allowed | Allowlists per tenant and role, empty by default | Nothing runs that nobody chose | A denylist; one list for all tenants |
| Arguments | The tool's JSON Schema with no extra properties, then rules per argument: hosts, paths, ranges | Arguments are model output | Trust the tool to check |
| Personal data in arguments | Placeholders by default; listed arguments get the real value from the user's own scope | A tool gets only the data it needs | Never restore; restore everything |
| Which calls need a person | By risk class, set by the operator: `send` and `irreversible` by default | Approval on the few calls that matter, so people keep reading | A flag per tool; every call |
| MCP servers | Listed and pinned: the exact command, or a container image by its digest, and the hash of the reviewed tool list | A server that changes after review is stopped | Trust the server; a registry's metadata |
| Credentials | One per server, never the user's token passed through | As the MCP specification requires; the gateway decides per user | The user's token |
| Where tools run | Local servers in a container with no network by default; in the process only for your own tools | Tools are code that model output drives | All in the process |

The reasons and trade-offs are in [design.md](design.md).

## What it can't do

**It checks what a call is allowed to do, not whether it is wise.** An injected call that fits the rules runs, or waits for a person who may approve it. It depends on the principal the application sets, until Identity & Access exists. See [Limits](checklist.md#risks-and-limits).

## Related layers

- [Guardrails](../eap_guardrails/) checks tool results, as their own source, before the model reads them, and checks tool descriptions when a server is added.
- [Sanitization](../eap_sanitization/): its placeholders and vault scopes decide which values a tool may receive.
- [Identity & Access](../eap_identity/) says whose behalf the agent acts on.
- [Observability & Audit](../eap_observability/) records each call, without its arguments or result.
- [FinOps](../eap_finops/) meters the model calls an agent makes; a tool's own cost comes with `spend`.
- [Policy Engine](../eap_policy/) can decide the allowlist from wider rules.

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | Where it sits, the registry and allowlists, argument checks, personal data in arguments, approval, MCP servers, sandboxes, limits, the audit record, configuration, patterns, decision guide, failure behavior, threat notes, tooling |
| [extension-points.md](extension-points.md) | Tools, runners, argument rules, approvers, server review, with the worked example: adding an MCP server |
| [checklist.md](checklist.md) | Targets, risks and limits, anti-patterns, production readiness |
| [reference/](reference/) | The code: the registry, allowlists, argument checks, limits, approval, the data guard, tools in the process, pinned MCP servers with the `pin` command, and the audit record. Example configs for [tools in the process](reference/examples/tool_gateway.yaml) and for [an MCP server](reference/examples/tool_gateway_mcp.yaml), with a [synthetic helpdesk server](reference/examples/helpdesk_mcp_server.py) |

## Status and roadmap

- **Now:** tools run in the process or on MCP servers pinned by their command and tool list, and every call is checked against the allowlist, its schema and rules, and the limits, waits for a person if its class needs one, gets real values only in the arguments it lists, and leaves an audit record. A server whose tools change is refused with `server_changed`.
- **Done in v0.3:** the contract changes for tool calls ([ADR-0005](../../adr/0005-tool-calls.md)); the registry, allowlists, argument checks, limits, and audit record (Day 24); approval and the data guard (Day 25); pinned MCP servers, the container and process runners, and the time a call adds (Day 25). The threat notes are in the [platform threat model](../../governance/threat-model.md#agent-tools).
- **Next (v0.3):** an IT helpdesk agent as the reference solution, with its Evaluation suites.
- **Later:** remote MCP servers over HTTP; an egress list for containers, through a proxy; gVisor and microVMs; a shared store for the limits.
