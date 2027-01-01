# Agent / Tool Gateway: Design

Designed in v0.2, built in v0.3 with an agentic reference solution. The code ([reference/](reference/)) runs the registry, the allowlist, the argument checks, the limits, the runner for tools in the process, and the audit record (Day 24), and approval, the data guard, and pinned MCP servers in a container or a process (Day 25). Remote MCP servers, egress lists, gVisor, and microVMs are designed here, not built.

## Goals and non-goals

**Goals**
- Every tool call an agent makes goes through one place, which decides whether it runs: the tool, its arguments, who asked, and for which tenant.
- Nothing is allowed unless it is listed, per tenant and role.
- Calls that send data out or can't be undone wait for a person.
- MCP servers are used only if they are listed and pinned, and only as long as their tools are what was reviewed.
- Tool results reach the model only through the same checks as any other untrusted text.
- Personal data stays behind placeholders, except in the arguments a tool is allowed to receive it in.
- Each call leaves an audit record, with no arguments and no results in it.

**Non-goals**
- Planning or running the agent. The agent's loop belongs to the application or an agent framework; the gateway checks each call that loop wants to make.
- Writing the tools. The gateway runs tools it is given, in the isolation the config names.
- Knowing who the user really is. The principal comes from the application, as everywhere in the platform, until [Identity & Access](../eap_identity/) exists.
- Judging whether a call is a good idea for the task. It checks what is allowed, not what is wise.

## Where it sits

The pipeline handles one model call. An agent makes many, with tool calls in between, so the gateway sits in the agent's loop, outside the pipeline:

```mermaid
sequenceDiagram
    participant A as Agent (application)
    participant P as Pipeline
    participant M as Model
    participant T as Tool Gateway
    participant X as Tool or MCP server
    A->>P: messages, with tool results as `tool` messages
    P->>M: placeholders, not personal data
    M-->>P: a reply with tool calls
    P-->>A: tool calls, checked by the output layers
    A->>T: each tool call, with the tenant, the principal, and the request
    T->>T: allowlist, arguments, approval, limits
    T->>X: the call, in its sandbox
    X-->>T: the result
    T-->>A: the result, or a refusal by code
    A->>P: the next request, with the result as a `tool` message
```

| | |
|---|---|
| **Called by** | The agent's runtime, once per tool call, never by the model directly |
| **Fails** | Closed, always: a call that can't be checked doesn't run. The agent gets a refusal code it can report |
| **Timeout** | Per tool, set in the config; the checks themselves have a budget of a few milliseconds |
| **Sees** | The call's tool name and arguments (with placeholders), the tenant, the principal, the request ID; the result, which it passes on |

The result goes back into the next pipeline request as a `tool` message with the call's ID. There, [Sanitization](../eap_sanitization/) replaces personal data in it before the model sees it, and [Guardrails](../eap_guardrails/) checks it as its own source, `tool`. The gateway doesn't repeat those checks; it makes sure results can't take another way to the model.

**Contract changes** (made on Day 23, in [ADR-0005](../../adr/0005-tool-calls.md)): a `ToolCall` (ID, tool, arguments) and its result in `eap_contracts`; tool calls on `Completion` and `StreamChunk`; a `tool_call_id` on `tool` messages; `tool` as a Guardrails source; shared reason names for refusals: `tool_not_allowed`, `arguments_invalid`, `approval_refused`, `approval_timeout`, `server_changed`, `tool_limit`. The stub's `call(principal, call)` gains the tenant and the request ID. Also decided there: the model is told about tools in `Context.tools`, set from what this gateway allows; streamed tool calls come whole; and Guardrails' output rules check tool calls' arguments, as they check replies.

## Components

```mermaid
flowchart LR
    In[Tool call] --> LM[Limits]
    LM --> R[Registry]
    R --> L[Allowlist]
    L --> D[Data guard]
    D --> V[Argument checks]
    V --> AP[Approval]
    AP --> X[Runner: in process, sandbox, MCP]
    X --> RS[Result handler]
    RS --> Out[Result or refusal]
    LM & L & V & AP & RS --> AU[(Audit record)]
```

| Component | Responsibility |
|---|---|
| Registry | Every tool the platform knows: its server, input schema, risk class, argument rules, the arguments that may receive personal data, where it runs, and the hosts it may reach. Built from the config and the pinned MCP servers at startup |
| Allowlist | Which tools each role of each tenant may call. Unknown and forbidden tools get the same refusal |
| Argument checks | The tool's JSON Schema, with no extra properties, then the tool's own rules: allowed hosts, path prefixes, value ranges |
| Data guard | Restores personal data only into the arguments the tool lists, from the user's own vault scope ([below](#personal-data-in-arguments)) |
| Approval | Holds calls whose risk class needs a person; binds each approval to the exact call |
| Limits | Calls per request and per agent run, the same call repeated, the time per tool |
| Runner | Runs the call where the config says: in the process, or on an MCP server, which runs in a container or as a process |
| Result handler | Limits the result's size, checks it against the tool's output schema if it has one, and marks it as a `tool` result for the next request |
| Audit record | One per call, through [Observability & Audit](../eap_observability/)'s chain |

## The registry and the allowlist

A tool's name is `server.tool`, so two servers can't offer the same name, and one can't shadow another's tool. The tools from MCP servers enter the registry only after their server is pinned ([below](#mcp-servers)); in-process tools are registered in code.

The **risk class** is set by the operator for each tool, in the config:

| Class | Means | Examples |
|---|---|---|
| `read` | Reads data; changes nothing | Look up an order, search documents |
| `write` | Changes data inside the organization | Create a ticket, update a record |
| `send` | Sends data outside, or to people | Send an email, post a message, call an outside API |
| `spend` | Costs money beyond the platform's own metering | Place an order, book travel |
| `irreversible` | Can't be undone | Delete records, transfer funds |

MCP tools carry hints such as `readOnlyHint` and `destructiveHint`. The [MCP specification](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) says clients must treat them as untrusted unless they come from trusted servers, so the gateway never takes a risk class from them. A tool without a class in the config isn't registered.

The allowlist is per tenant and role, and empty by default. The tenant comes from the caller's API key, as in the [AI Gateway](../eap_gateway/); the roles come from the principal the application sets. A role that isn't listed can call nothing.

## Argument checks

Arguments are model output, so they are untrusted. Each call is checked against the tool's input schema, which MCP requires every tool to have; properties the schema doesn't list are refused, not ignored. Then the tool's own rules apply:

| Rule | Checks | Example |
|---|---|---|
| `hosts` | A URL or email argument points only to listed hosts | `to` only at `example.com` |
| `paths` | A path argument stays under listed prefixes, after resolving `..` | `/srv/reports/` |
| `max` / `min` | A number stays in range | An amount up to 500 |
| `pattern` | A string has the expected form | An order ID like `A-123` |

A failed check refuses the call with `arguments_invalid` and the name of the rule, never the value. The model can try again; the limits stop it from trying forever.

In the code, the schema is checked with [`jsonschema`](https://pypi.org/project/jsonschema/) (4.26.0, MIT, checked 2026-12-28), as JSON Schema 2020-12. Each object the schema defines, at the top and under `properties`, `items`, `prefixItems`, and `$defs`, refuses properties it doesn't list; a schema that sets `additionalProperties` to anything but `false` there isn't loaded. Branches of `allOf`, `anyOf`, and the like aren't closed, because they narrow an object rather than define it, and closing them would refuse every argument a branch doesn't name. A `$ref` must point inside the schema, so nothing is fetched. `format` isn't checked; use `pattern`. The rule's name is `schema.` and the schema keyword that failed, such as `schema.required`, or the argument and its rule, such as `to.hosts`. A rule on a list applies to each item. `hosts` takes `http` and `https` URLs, with no user part and no backslash, and single email addresses, and matches the host exactly; `paths` takes absolute POSIX paths.

## Personal data in arguments

The model sees `<EMAIL_1>`, not the address, so its tool calls carry placeholders too. That is the safe default: a tool that only needs to pass a value along, or doesn't need it at all, never receives it.

Some tools need the real value: an email tool needs the address. For those, the tool's config lists the arguments that may receive personal data, and how:

| Setting | Restores | When to use it |
|---|---|---|
| (none) | Nothing: the tool gets placeholders | Most tools |
| `value` | An argument that is exactly one placeholder, such as `"to": "<EMAIL_1>"` | Lookups by email or ID |
| `text` | Placeholders inside a text argument, such as an email body | Only for `send` tools, which wait for a person by default |

Values come from the vault scope of the request or session the call belongs to, which the gateway gets from the server side, never from the call. A placeholder from another scope stays a placeholder. Values are never restored into a URL, as in [Sanitization](../eap_sanitization/design.md#tokens-and-the-vault). A placeholder in an argument that isn't listed stays as it is, and is recorded as a finding, because it shows the model trying to pass data where it wasn't expected.

In the code, the data guard comes before the argument checks, so the schema and the rules check what the tool will receive: a `hosts` rule on `to` checks the real address, not `<EMAIL_1>`. A refusal still names the rule, never the value. Values are read only for a tool that lists arguments, and only from the session scope (tenant, user, and the session ID the agent's runtime passes), because a request's scope is deleted when its reply is restored. Without a session, a vault, or a value in that scope, the placeholder stays. Only top-level string arguments are restored. `text` doesn't restore a placeholder in a word that contains a scheme (`https:`, `mailto:`), `www.`, or a Markdown link's `](`. The vault's reader, `VaultReader`, and `Scope` are shared types in `eap_contracts` ([ADR-0005](../../adr/0005-tool-calls.md#addendum-the-vaults-reader-2026-12-30)), so the gateway reads Sanitization's vault without importing it. The audit record counts the placeholders restored and kept, never which ones.

Results can hold new personal data, such as a customer record. The gateway passes them on as they are; Sanitization replaces the data in the next request, before the model sees it.

## Approval by a person

By default, calls in the classes `send` and `irreversible` wait for a person; `required_for` in the config changes the list, and many teams add `spend`. A call that waits goes, with the ID of a pending approval, to the `Approver` the application gives the gateway, which asks the person; the gateway waits for the answer up to `timeout_s`, and the agent's run waits with it.

- **What the approver sees:** the tool, its server, its risk class, and the arguments as the tool will receive them. Restored values are shown only to an approver who may see them, which is the user themself; another approver sees placeholders.
- **Bound to the call:** an approval is for one call with exactly those arguments, once. A changed argument needs a new approval.
- **Never written by the model:** the approver sees the call itself, not a summary the model wrote of it.
- **No answer is no:** a call nobody approves within `timeout_s` is refused with `approval_timeout`.
- **Who approves:** the user, or for the classes in `second_person_for`, someone other than the user. The audit record keeps the approver's ID and what became of the approval: `approved`, `refused`, `timeout`, or `unavailable` when no one could be asked.
- **In the code:** an answer must carry the pending call's ID, or it counts as no. The approver gets the arguments from `arguments_for(person)`, which gives real values to the user only, and a copy, so changing what was shown doesn't change what runs. An approver that fails, or isn't given, means no.

Approval doesn't make a call safe; it moves the decision to a person. People who approve many calls stop reading them, so approval belongs on the few calls that matter, and the [checklist](checklist.md#risks-and-limits) asks for its rate to be watched.

## MCP servers

The gateway is an MCP client to the servers it uses. Only servers listed in the config are used, and each is pinned:

| | Local server (`stdio`) | Remote server (HTTP) |
|---|---|---|
| **Pinned by** | The exact command, or a container image by its digest | Its URL, fixed in the config |
| **Tools pinned by** | The SHA-256 of its tool list as reviewed: names, descriptions, input and output schemas, annotations | The same |
| **Runs** | In a sandbox, with no network unless the config lists hosts; the exact command is in the config | On its owner's side; the gateway reaches only that URL |
| **Credentials** | From the environment the gateway gives it, per server | The gateway's own, per server, from a secrets manager |

**The tool list is checked, not trusted.** Each time the gateway connects, and when a server announces that its tools changed, it hashes the list again. If the hash differs from the pinned one, the server's tools are refused with `server_changed` until someone reviews the new list and updates the pin. This covers a server that changes its descriptions after it was approved; it doesn't cover a server that changes what a tool does while keeping its description.

**In the code**, the gateway is a client built on the official [MCP Python SDK](https://pypi.org/project/mcp/), the optional `mcp` extra, and speaks to local servers over stdio; HTTP isn't built. `McpServers` starts every server the config lists and checks each one before any of its tools is registered:

- **The pin** is the SHA-256 of the tool list in a canonical form: each tool's name, title, description, input and output schemas, and annotations, sorted by name, as JSON with sorted keys. `_meta` and icons aren't part of it, because the model never sees them. A tool added or removed changes the hash too. `python -m eap_tool_gateway pin SERVER --config FILE` starts the server, prints those parts for review, escaped so a description can't send control characters to the terminal or show text backwards, and prints the hash and whether it matches the config.
- **At start,** a list that doesn't match its pin stops the gateway from starting: nothing that wasn't reviewed is registered. So does a configured tool the server doesn't offer. A tool the server offers but the config doesn't list is never registered, though the pin covers it.
- **While it runs,** the gateway listens for changes (`subscriptions/listen` on MCP 2026-07-28, and the older `notifications/tools/list_changed`), and hashes the list again on each one. A list that differs, can't be listed, or stops being watched refuses the server's tools with `server_changed` for as long as the gateway runs, and `allowed` no longer offers them. Changing the list back doesn't lift it: only a restart with a reviewed pin does. A call whose server changed while it ran is refused too.
- **Names** become `server.tool`. A server's tool whose name isn't 1 to 64 letters, digits, `_`, or `-` can't be configured, so it never runs; `pin` counts them. A tool in the process can't take a configured server's name.
- **Results** pass on as text. An error result is `tool_error`, with `ToolReportedError` in the record and never its text; any other content, such as an image, is `tool_error` too.
- **Risk classes** come from the config only; a server's `readOnlyHint` changes nothing.

**Descriptions are reviewed when a server is added.** Tool descriptions go to the model, so instructions hidden in them reach it. They are checked once, at review, with Guardrails' input checks and by a person, and then kept fixed by the pin.

**Tokens are never passed through.** The [MCP security best practices](https://modelcontextprotocol.io/specification/2026-07-28/basic/security_best_practices) say a server must not accept tokens that weren't issued for it. The gateway never forwards the agent's or the user's token to a server; it uses a credential issued for that server. Because one gateway credential then acts for many users, the allowlist and the vault scopes, not the server, decide what each user may do, and the server's credential gets only the access the listed tools need.

**Other MCP features are off by default.** Resources and prompts from servers are treated like tool results. Sampling, a server asking the client to call a model, would go through the AI Gateway with a route and a budget, or not at all. Elicitation, a server asking the user for input, is passed to the application, never answered by the agent. In the code, none of them is offered: the client sets no sampling, elicitation, or roots handler, so a server that asks gets an error, and its call is `tool_error`. Resources and prompts aren't read.

## Where tools run

| Option | Isolates | Costs | Choose it for |
|---|---|---|---|
| In the process | Nothing: the tool has the gateway's memory, keys, and network | Nothing | Read-only tools you wrote and review like the gateway's code |
| Container | Files, processes, and network, with a shared kernel | Start-up time; a container runtime | Most local MCP servers, with no network by default |
| gVisor | As a container, with a user-space kernel between the tool and the host's kernel | Some system calls are slower or missing | Code you didn't write, at high density |
| MicroVM, such as Firecracker | Its own kernel, in a virtual machine | A VM per tool or per call; KVM on the host | Code that runs what the model writes, or untrusted code |
| A separate service | Network and credentials only | Running the service | Tools owned by another team, behind their own controls |

Each tool's network is closed unless its config lists hosts. A sandbox without an egress limit still lets an injected call send data anywhere.

**In the code**, a local server runs in one of two ways, set by `runs_in`:

- **`container`, the default:** the gateway runs `docker run --rm --interactive` with `--network none`, `--read-only`, a small `/tmp` that can't run programs, `--cap-drop ALL`, `no-new-privileges`, the user `65534` (nobody), and limits on memory (no swap) and processes. The image must be named by its digest, `name@sha256:…`, because a tag can be moved. Variables are passed with `--env NAME`, by name only, so a value is never on a command line. Another runtime with the same flags, such as Podman, can be passed in code. The tests check this command line as text; nothing in the repository runs a container.
- **`process`:** the command runs on the host, as given, with no shell. For servers you wrote and review like code, such as the [example](reference/examples/helpdesk_mcp_server.py).

Either way, the server gets only the variables its config names, in `env`, plus a few the MCP SDK passes so that a program can start (`PATH`, the home folder, the user's name, and on Windows the system folders and `TEMP`); inside a container it sees only the named ones. A variable that isn't set stops the start. There is no egress list yet: a container has no network at all, and a server that needs one runs as a process or waits for an egress proxy.

## Limits

- `calls_per_request` and `calls_per_run` stop loops; the same call with the same arguments three times in a row (`repeats`) stops the run with `tool_limit`. A stopped run stays stopped: every later call in it is refused.
- Every call counts, refused or not, so a model that keeps sending bad calls is stopped too. A request is one model reply's calls; a run is what the agent's loop names with one `run_id`, and without one, the request is the run.
- In the code, counts are kept in memory, per process: two copies of the gateway count separately, and only the latest `runs_tracked` runs are kept. A shared store, as for FinOps' spend, comes when a deployment needs one.
- Each tool has a timeout; a call that times out is refused. In the code, the call is cancelled and the server keeps running for the next one.
- Results are limited in size before they go back to the agent.
- [FinOps](../eap_finops/) meters the model calls a run makes, as today; metering a tool's own cost is designed for v0.3, with the `spend` class.

## The audit record

One record per tool call, in the same chain as the requests, with the fields [Observability & Audit](../eap_observability/design.md#the-audit-record) checks for their form: request ID, run ID, tenant, caller, call ID, tool, server, risk class, decision (`allowed` or `refused`), reason code, the failed rule's name, an error's type, whether the result was cut, what became of an approval, the approval ID and the approver ID, the number of placeholders restored and kept, duration. Never the arguments, the result, or a hash of them: a hash of a short value, such as an email address, can be guessed.

A tool's name is recorded only when the caller may call it; otherwise the record says `unknown.unknown`, because a name the model made up can be any text that fits the form. The gateway doesn't import Observability: it writes to an `AuditWriter` (`append`, `healthy`), and Observability's `ChainWriter` is one, so the solution passes the same writer to both.

## Configuration

A sketch of `tool_gateway.yaml`. The code reads every part, as in the examples for [tools in the process](reference/examples/tool_gateway.yaml) and for [an MCP server](reference/examples/tool_gateway_mcp.yaml), except a remote server (`transport: http`), which isn't built. Server commands and addresses come from this file, which is reviewed like code, never from a request or the model.

```yaml
tool_gateway:
  limits:
    calls_per_request: 10
    calls_per_run: 50
    repeats: 3
    result_max_chars: 20000
  approval:
    required_for: [send, irreversible]
    second_person_for: []
    timeout_s: 300
  servers:
    crm:                              # a local MCP server
      transport: stdio
      runs_in: container              # the default: no network, read-only, no privileges
      image: "registry.example.com/crm-mcp@sha256:<64 hex digits>"
      env: [CRM_TOKEN]                # the NAMES of its variables, never the values
      tools_sha256: "<hash of the tool list as reviewed>"
    mail:                             # a remote MCP server: designed, not built
      transport: http
      url: "https://mail-tools.internal.example/mcp"
      tools_sha256: "<hash of the tool list as reviewed>"
      credential_env: MAIL_TOOLS_TOKEN  # the NAME of the variable, never the token
  tools:
    crm.find_customer:
      risk: read
      personal_data: {email: value}
    crm.create_ticket:
      risk: write
    mail.send:
      risk: send
      rules: {to: {hosts: [example.com]}}
      personal_data: {to: value, body: text}
  allow:
    acme:
      support-agent: [crm.find_customer, crm.create_ticket]
      supervisor: [crm.find_customer, crm.create_ticket, mail.send]
```

## Patterns and trade-offs

| Pattern | How it works | Pros | Cons | Latency / cost |
|---|---|---|---|---|
| **Gateway in the agent's loop** (chosen) | The runtime sends every call through the gateway | One place for every rule and record; any agent framework | The runtime must not call tools directly; the network must enforce it | Milliseconds per call, plus the tool |
| Checks inside each tool | Each tool checks its own callers | No extra component | Rules differ per tool; no shared record; MCP servers are written by others | None extra |
| An MCP proxy only | A proxy in front of MCP servers | Fits MCP clients as they are | In-process tools and non-MCP APIs bypass it | Similar |
| A framework's own guard | The agent framework checks calls | Little set-up | Tied to one framework; often only names, not arguments | Low |

## Decision guide

- **Put every tool behind the gateway when** an agent acts for users, or reads text from outside: email, web pages, documents. That is when injected instructions turn into actions.
- **Use `value` restoring, not `text`, when** a tool needs one value, such as an address to look up. Keep `text` for `send` tools that wait for a person.
- **Run a tool in the process only when** you wrote it, it only reads, and you review it like the gateway's code. Everything else runs in a sandbox, and code the model writes runs in a microVM.
- **Use a remote MCP server when** its owner runs it under controls you trust; pin its tool list anyway.
- **Add `spend` to `required_for` when** a tool can cost real money.
- **Avoid giving an agent the user's own token** to call tools: it can then do everything the user can, and the gateway can't see or limit it.

## Failure behavior

| Situation | Result |
|---|---|
| Unknown or forbidden tool | Refused with `tool_not_allowed`; the same for both, so the agent can't probe what exists |
| Arguments fail the schema or a rule | Refused with `arguments_invalid` and the rule's name |
| Approval refused, or no answer in time | Refused with `approval_refused` or `approval_timeout` |
| A server's tool list changed | Its tools refused with `server_changed` until the pin is updated. At start, the gateway doesn't start |
| A server can't be listed again, or stops being watched | Its tools refused with `server_changed`, as for a change: what can't be checked doesn't run |
| A server answers with an error, or with something other than text | Refused with `tool_error`; `ToolReportedError` or `UnsupportedContent` in the record, never the error's text |
| Too many calls, or the same call repeated | Refused with `tool_limit`; the run should end |
| The tool times out | Refused with `tool_timeout`, a code of this layer |
| The tool fails, or returns something other than text | Refused with `tool_error`; the error's type goes in the audit record, never its text, which can hold data |
| A check itself fails | Refused with `check_failed`: what can't be checked doesn't run |
| The gateway itself is down | No tool calls run; the agent can still answer in text |
| The audit record can't be written | Calls are refused with `audit_unavailable` while the writer reports itself unhealthy, and the first record that is written lifts it, as with the [audit gate](../eap_observability/design.md#failure-behavior). A call whose own record fails has already run, so its result is returned; a record written before the call runs comes in v0.4 |

## Threat notes

Collected here on the design day, and updated with the code on Day 25. The [platform threat model](../../governance/threat-model.md) groups them under [Agent tools](../../governance/threat-model.md#agent-tools) and ranks the ones that matter most; a test keeps the two word for word the same.

| Threat | Where it applies | Mitigation in this layer | Remaining risk |
|---|---|---|---|
| Injected instructions make the agent call a tool to send data out | Allowlist, arguments | Tools allowed per role; hosts listed per argument and per sandbox; `send` waits for a person | Misuse within what a tool is allowed; approvers who approve without reading |
| Hidden instructions in a tool's description | MCP servers | Descriptions printed by `pin` for review, with Guardrails' checks and by a person, when the server is added; kept fixed by the pin | Instructions the review misses |
| A server changes its tools after review | MCP servers | The tool list's hash checked at start and at every change notice; a list that differs, or can't be checked, refuses the server's tools until a restart with a reviewed pin | A server that changes behavior without changing its descriptions, or changes its list without saying so |
| One server's tool shadows another's | Registry | Names are `server.tool` and unique | – |
| Injected instructions in a tool result | Results | Results reach the model only as `tool` messages, checked by Guardrails as their own source; size limit | What the input checks miss (CHK-01) |
| Arguments that reach other files or addresses: `..` in paths, internal URLs | Argument checks | JSON Schema with no extra properties; host and path rules, applied after resolving the path | Tools without rules for the arguments that matter |
| Personal data restored into a third party's tool | Data guard | Placeholders by default; only listed arguments, from the user's own scope, never inside URLs | Listed tools receive real data, and keep it as long as their owner does |
| The gateway's credential used for a user who may not use it (confused deputy) | MCP servers | No tokens passed through; a credential per server with only the access its listed tools need; the allowlist and scopes decide per user | One credential still acts for many users |
| A local server runs harmful code on the host | Runner | The exact command, or an image by its digest; by default in a container with no network, a read-only file system, no privileges, and only the variables it names | Escapes from a container; servers run as a process; choose gVisor or a microVM |
| Approval given without reading, or for a call other than the one shown | Approval | The call itself shown, never a summary by the model; bound to its exact arguments, once; no answer is no | People who approve many calls |
| Loops and runaway calls | Limits | Calls per request and per run; repeated calls stopped; timeouts; FinOps budgets for the model calls | Cost within the limits; a tool's own cost until it is metered |
| A tool's hints trusted as its risk | Registry | Risk class set by the operator; hints ignored, as the specification requires | A wrong class in the config |
| Arguments or results in logs and the audit trail | Audit record | Tool, decision, and codes only; errors by type | The tool's own logs |
| A server uses sampling or elicitation to reach the model or the user | MCP servers | Never offered: the client sets no sampling, elicitation, or roots handler, so a server that asks gets an error | – |
| The application names the user, so roles can be claimed | Allowlist | Roles from the principal the application's server sets, never from text | Until Identity & Access exists (ACC-07) |

## Tooling landscape (as of 2026-12)

Public, verifiable facts only, checked on 2026-12-15, except where a row gives its own date. Tools here are options to compare or plug in, not endorsements.

| Tool | Type | Fits which pattern | Notes |
|---|---|---|---|
| [MCP Python SDK](https://pypi.org/project/mcp/) | Open source (MIT) | The gateway as a client: the optional `mcp` extra | Checked on 2026-12-31: version 2.4.1, uploaded to PyPI on 2026-12-23, for Python 3.11 and later; speaks MCP 2026-07-28 and older versions, and connects to a server in memory for tests. Brings Starlette, Uvicorn, `httpx2`, `pyjwt[crypto]`, OpenTelemetry's API, and `pywin32` on Windows; all under MIT, BSD, Apache-2.0, or the PSF license |
| [Model Context Protocol](https://modelcontextprotocol.io/specification/2026-07-28) | Open specification | Servers and the gateway as a client | Version 2026-07-28. "There SHOULD always be a human in the loop with the ability to deny tool invocations"; tools have an input schema; annotations are untrusted unless from trusted servers; servers must not accept tokens not issued for them |
| [MCP Registry](https://modelcontextprotocol.io/registry/about) | Open, run by the MCP project | Finding servers | In preview: "Breaking changes or data resets may occur". Holds metadata that points to packages, not the code, and leaves security scanning to package registries and others |
| [Docker MCP Gateway](https://docs.docker.com/ai/mcp-catalog-and-toolkit/mcp-gateway/) | Open source; a governed version is invite-only | MCP proxy, sandbox | Runs MCP servers "in isolated Docker containers with restricted privileges, network access, and resource usage"; injects credentials |
| [Microsoft MCP Gateway](https://github.com/microsoft/mcp-gateway) | Open source (MIT) | MCP proxy | A reverse proxy and management layer for MCP servers on Kubernetes; its current version needs MCP 2026-07-28 clients |
| [Amazon Bedrock AgentCore Gateway](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.html) | Commercial | Managed tool gateway | Turns APIs and Lambda functions into MCP tools; OAuth for callers, and credential injection per tool |
| [Snyk Agent Scan](https://github.com/snyk/agent-scan) | Open source (Apache-2.0) | Reviewing servers | Looks for tool poisoning, shadowing, and toxic flows. Sends tool names and descriptions to its API; it starts the servers it scans, so run it in a sandbox |
| [gVisor](https://gvisor.dev/) | Open source | Sandbox | A user-space kernel for sandboxing without a virtual machine; a CNCF sandbox project, created by Google |
| [Firecracker](https://firecracker-microvm.github.io/) | Open source (Apache-2.0) | Sandbox | MicroVMs for multi-tenant container and function services |

Any of them can sit behind this design: a proxy as the runner, a scanner in the review, a sandbox under the runner. The allowlist per tenant and role, the pinned tool list, the data guard, and the record without arguments stay the same.

## References

- [Guardrails](../eap_guardrails/design.md): tool results checked as their own source, and tool calls' arguments with the output rules
- [Sanitization](../eap_sanitization/design.md): placeholders, vault scopes, and why values aren't restored in URLs
- [AI Gateway](../eap_gateway/design.md): tenants from API keys, the same refusal for unknown and forbidden, addresses never from requests
- [Observability & Audit](../eap_observability/design.md): the record's checked fields and the audit gate
- [Platform threat model](../../governance/threat-model.md): agent tools are out of its scope until this layer is built; ACC-07 and CHK-01, which this layer depends on
- [OWASP Top 10 for LLM Applications](https://genai.owasp.org/llm-top-10/): LLM06:2025 Excessive Agency, and LLM01:2025 Prompt Injection, which turns into actions through tools. How every layer maps: [governance/owasp-llm-top-10.md](../../governance/owasp-llm-top-10.md)
