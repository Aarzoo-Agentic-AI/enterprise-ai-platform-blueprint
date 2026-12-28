# Agent / Tool Gateway: Extension Points

Designed in v0.2; the code comes in v0.3. The interfaces below are the plan, and may change with the code. Today's [stub](reference/src/eap_tool_gateway/layer.py) has `ToolGateway` and `ToolDenied`; `ToolCall`, `ToolResult`, and the refusal reasons are in the shared contracts ([ADR-0005](../../adr/0005-tool-calls.md)).

## What you can replace or add

| Extension point | Interface (planned) | Default in the design | Examples of what to plug in |
|---|---|---|---|
| Tools in the process | `Tool`: a name, an input schema, and `async run(arguments)` | None | Read-only tools you wrote |
| Runners | `Runner`: runs one call for a tool, where its config says | Container for local MCP servers; HTTP for remote ones | gVisor, a microVM such as Firecracker, a proxy such as Docker's or Microsoft's MCP gateway |
| Argument rules | `ArgumentRule`: checks one argument, returns a rule name on failure | `hosts`, `paths`, `max`, `min`, `pattern` | A customer ID that must belong to the tenant |
| Approvers | `Approver`: receives a pending call, answers approved or refused | None: every call that needs a person is refused until one is set | The application's own confirmation screen, a ticket queue, a chat message to a second person |
| Server review | A command that lists a server's tools and prints the hash to pin | `python -m eap_tool_gateway pin SERVER` (planned) | A scanner such as Snyk Agent Scan, in a sandbox, before the pin |
| Audit sink | The [Observability & Audit](../eap_observability/extension-points.md) chain | The platform's audit chain | Anything that layer accepts |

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

## Rules for plug-ins

- Depend only on `eap_contracts`, never on another layer's package.
- A runner never logs arguments or results, and reports errors by type, never their text.
- A runner enforces the tool's timeout and egress list itself; the gateway can't reach into a sandbox.
- An approver shows the call exactly as the tool will receive it, never a summary written by the model, and answers no when it can't ask anyone.
- A tool in the process gets no keys, files, or network it doesn't need; it runs with the gateway's own permissions, so review it like the gateway's code.
- Never pass the user's or the agent's token on to a tool or a server.
