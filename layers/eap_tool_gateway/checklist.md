# Agent / Tool Gateway: Checklist

Targets for the code in v0.3. The time a call adds is measured on one computer: see the [benchmark](../../benchmarks/results/tools.md) and [how it is measured](../../benchmarks/README.md#how-the-tool-gateway-is-measured).

## Non-functional requirements

| Area | Target | Notes |
|---|---|---|
| Latency (p95 added per call) | Under 5 ms, without the tool and without waiting for a person | Schema and rule checks, a vault lookup when arguments are listed, an audit record. Measured: under 0.5 ms on every path, with the hash-chained audit record and with an MCP server in memory |
| Approval wait | `timeout_s`, 300 by default | No answer is no |
| Availability | Fails closed | No tool runs while the gateway, the approver, or the audit log is down; the agent can still answer in text |
| Security | Nothing allowed unless listed; every MCP server pinned | Tools run in a sandbox unless they are your own read-only code |
| Multi-tenancy | Allowlists per tenant and role; vault scopes per user | One tenant's tools and values are never reachable from another's calls |

## Risks and limits

| Risk or limit | Impact | Mitigation |
|---|---|---|
| Allowed tools can still be misused within their rules | An injected call that fits the rules runs | Few tools per role; tight argument rules; `send` and `irreversible` wait for a person |
| People approve without reading | Approval becomes a click | Approval only on the classes that matter; watch the approval rate, and how fast approvals come |
| A server changes what a tool does without changing its description | The pin doesn't notice | Prefer servers you run, at pinned versions; remote servers from owners you trust |
| A server changes its tool list without saying so | The gateway notices only at its next start | Restart the gateway on a schedule; containers by digest, so the server's code can't change under it |
| A container has no network at all | A server that needs one runs as a process, on the host | An egress proxy with a list per server, designed, not built; run such servers on a separate host |
| The principal comes from the application | A wrong role gets another role's tools | Identity & Access (Planned); the application's server sets the principal, never text |
| Tool results carry injected instructions | The model may follow them | Guardrails checks results as their own source; some attacks get through ([CHK-01](../../governance/threat-model.md#attacks-on-the-checks)) |
| Tools listed for personal data receive real values | Their owners keep them | List as few as possible; check each tool's retention |
| A tool's own cost isn't metered yet | Spend outside the platform's budgets | `spend` in `required_for`; metering is designed for v0.3 |

## Anti-patterns

- **Giving the agent the user's token:** the agent can then do everything the user can, and nothing in between sees it. Use a credential per server with only the access its tools need.
- **Taking a tool's risk from its hints:** `readOnlyHint` is written by the server. Set the class yourself.
- **One allowlist for every tenant:** a tool one tenant needs becomes available to all. Allow per tenant and role.
- **Restoring every placeholder in every argument:** each tool then receives all the personal data in the conversation. List the arguments that need it.
- **An approval screen with the model's summary:** the model can describe a harmful call as a harmless one. Show the call.
- **Local MCP servers on the host:** a server is code someone else wrote, running with your permissions. Use a sandbox with no network by default.
- **Turning off the tool list check to get past `server_changed`:** that is the moment it exists for. Review and pin again.

## Production-readiness checklist

For teams building this layer from the design.

- [ ] Every tool call goes through the gateway, and the network stops the agent from reaching tools directly
- [ ] Each tool has a risk class, rules for the arguments that matter, and a timeout
- [ ] Allowlists per tenant and role reviewed; roles come from your identity provider
- [ ] Every MCP server pinned, its descriptions reviewed, and run in a sandbox with an egress list
- [ ] Approval set for `send`, `irreversible`, and, if tools can spend money, `spend`; tested with no answer
- [ ] Arguments that receive personal data listed, and each such tool's retention checked
- [ ] Results go back only as `tool` messages through the pipeline's input checks
- [ ] Audit records for every call, with no arguments or results; checked with marker text
- [ ] Limits on calls per request and per run tested with a looping agent
- [ ] Refusals tested: another tenant, another role, an extra argument, a host not listed, a changed server
