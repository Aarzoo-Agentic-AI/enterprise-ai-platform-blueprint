# Agent / Tool Gateway: Extension Points

Designed in v0.2; the code comes in v0.3. Built so far, in [reference/](reference/src/eap_tool_gateway/gateway.py): `ToolGateway`, `AllowlistToolGateway`, `Tool`, `AuditWriter`, and `Approver`, with the vault read through the shared `VaultReader`. Runners and server review are the plan, and may change with the code. `ToolCall`, `ToolResult`, and the refusal reasons are in the shared contracts ([ADR-0005](../../adr/0005-tool-calls.md)).

## What you can replace or add

| Extension point | Interface | Default in the design | Examples of what to plug in |
|---|---|---|---|
| Tools in the process | `Tool(spec, run)`: a `ToolSpec` with the name, description, and input schema, and `async run(arguments) -> str`. Built in part 1 | None | Read-only tools you wrote |
| Runners | `Runner` (planned): runs one call for a tool, where its config says | Container for local MCP servers; HTTP for remote ones | gVisor, a microVM such as Firecracker, a proxy such as Docker's or Microsoft's MCP gateway |
| Argument rules | The built-in rules are in part 1; a plug-in interface for your own is planned | `hosts`, `paths`, `max`, `min`, `pattern` | A customer ID that must belong to the tenant |
| Approvers | `Approver.ask(pending) -> Answer`: receives a pending call, answers approved or refused, with the pending call's ID and the approver's. Built | None: every call that needs a person is refused until one is set | The application's own confirmation screen, a ticket queue, a chat message to a second person |
| Server review | A command that lists a server's tools and prints the hash to pin | `python -m eap_tool_gateway pin SERVER` (planned) | A scanner such as Snyk Agent Scan, in a sandbox, before the pin |
| Audit sink | `AuditWriter`: `append(record)` and `healthy()`. Built in part 1 | The platform's audit chain: Observability's `ChainWriter` fits, passed in code | Anything [Observability & Audit](../eap_observability/extension-points.md) accepts |

## Worked example: adding an MCP server

Planned; the commands and names come with the code in v0.3. The steps don't change with them.

1. **Review the server.** Read its tool list: names, descriptions, schemas, and what each tool can reach. Run the Guardrails input checks on the descriptions, and a scanner if you use one. Decide each tool's risk class yourself; don't take it from the server's hints.

2. **Pin it.** For a local server, the exact package version and the hash of the file; for both kinds, the hash of the tool list you reviewed:

   ```
   python -m eap_tool_gateway pin crm --config configs/tool_gateway.yaml
   ```

   prints `tools_sha256` for the tools it found. If the list isn't the one you reviewed, stop.

3. **Add it to the config**, with only the tools you want, each with a risk class, its rules, and the arguments that may receive personal data:

   ```yaml
   tool_gateway:
     servers:
       crm:
         transport: stdio
         package: "pypi:example-crm-mcp==1.4.2"
         sha256: "<hash of the package file>"
         tools_sha256: "<printed by pin>"
         runs_in: container
         egress: [crm.internal.example]
     tools:
       crm.find_customer:
         risk: read
         personal_data: {email: value}
     allow:
       acme:
         support-agent: [crm.find_customer]
   ```

4. **Test it** with calls that must be refused as well as one that must run: another role, an extra argument, a host not listed, a placeholder from another scope. The v0.3 reference solution will have these as Evaluation suites.

When the server is updated, the hash no longer matches and its tools are refused with `server_changed`. Review the new list and pin it again; never turn the check off to get past it.

## Adding a tool in the process

Built in part 1. The tool's code gives what the model is told; the config gives what the operator decides. A tool needs both, or the gateway doesn't start:

```python
from eap_contracts import ToolSpec
from eap_tool_gateway import Tool, load_tool_gateway


async def search(arguments: dict) -> str:
    return "T-1: printer offline"  # text only; the gateway cuts it to result_max_chars


tools = [
    Tool(
        ToolSpec(
            name="tickets.search",
            description="Search open tickets.",
            input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
        ),
        search,
    )
]
# writer: an AuditWriter; vault: a VaultReader, such as Sanitization's; approver: an Approver
gateway = load_tool_gateway("tool_gateway.yaml", tools, writer, vault=vault, approver=approver)
result = await gateway.call(
    "tenant-a", principal, request_id, tool_call, run_id=run_id, session_id=session_id
)
```

`gateway.allowed(tenant, principal)` gives the tools to put in `Context.tools`. `session_id` is the same session Sanitization uses, set by the application's server: without it, tools get placeholders. A refusal comes back as a `ToolResult` with `refused` set, so the agent's loop passes it to the model like any result.

## Rules for plug-ins

- Depend only on `eap_contracts`, never on another layer's package.
- A runner never logs arguments or results, and reports errors by type, never their text.
- A runner enforces the tool's timeout and egress list itself; the gateway can't reach into a sandbox.
- An approver shows the call exactly as the tool will receive it, never a summary written by the model, and answers no when it can't ask anyone.
- A tool in the process gets no keys, files, or network it doesn't need; it runs with the gateway's own permissions, so review it like the gateway's code.
- Never pass the user's or the agent's token on to a tool or a server.
