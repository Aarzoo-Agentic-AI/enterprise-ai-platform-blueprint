# Request Pipeline

Runs the layers in order around the model call: package `eap-pipeline`, import `eap_pipeline`. "Pipeline" here means the **request pipeline, not CI/CD**: it handles each user request while the platform is running.

```
request → pre layers → model call → post layers → reply
             every path ends in: finally layers
```

Try it offline, with no API key:

```
uv run tasks.py demo
```

## Real-world example

An illustration with synthetic data: a bank puts the pipeline between its support chatbot and the AI model, so no message reaches the model unchecked. A customer writes:

> I'm Jane Doe, jane.doe@example.com. Why was I charged $40?

| Step | What happens | Why the bank cares | Today |
|---|---|---|---|
| 1. Budget check | Is the support team within its AI budget? Yes | No surprise bills | Planned |
| 2. Sanitization | The model will see `I'm <PERSON_1>, <EMAIL_1>. Why was I charged $40?` | Detected personal data isn't sent to the AI vendor | Stand-in (emails only) |
| 3. Input guardrails | Is it an attack? No | Stops tricks like "ignore your instructions" | Stand-in (one phrase) |
| 4. AI Gateway | Sends it to a model, or to a backup if that one is down | Not tied to one vendor | Stand-in (one mock model) |
| 5. Output guardrails | Is the reply safe? Yes | No harmful replies | Planned |
| 6. Detokenize | Puts the real values back into the reply | The customer sees a normal answer | Planned |
| 7. Cost and audit | Records tokens, cost, and decisions, never the conversation | Evidence for auditors | Audit works; cost is planned |

If the message is an attack, step 3 blocks it: the model is never called, the customer gets a policy message, and step 7 still records the request.

The chatbot's own code stays small:

```python
result = await pipeline.run(context)  # the customer's message and the tenant
return result.reply                   # the only text the customer sees
```

To add a check, the bank builds or installs a layer, registers it when creating the pipeline, and adds its name to the YAML. Other apps can use the same pipeline with different layers.

For the same kind of request in technical detail, see [reference-flow.md](../architecture/reference-flow.md).

## What's here

| File | What it does |
|---|---|
| [runner.py](src/eap_pipeline/runner.py) | Runs one request; applies timeouts, fail modes, and blocking |
| [config.py](src/eap_pipeline/config.py) | Reads the YAML layer order; rejects unknown keys and repeated layers |
| [call.py](src/eap_pipeline/call.py) | `DirectCall`: calls one provider; stands in for the AI Gateway layer |
| [audit.py](src/eap_pipeline/audit.py) | `AuditLog`: one JSON line per request, with no raw content |
| [examples/](examples/) | The demo and its configuration, with stand-in layers |

## Configuration

```yaml
pipeline:
  pre: [demo.mask_email, demo.block_injection]
  call: gateway
  post: []
  finally: [audit]
```

Optional keys: `call_timeout_ms` (default 30000), `on_block` and `on_error` (status and message template), and `messages` (your own templates). The pipeline refuses to start if a layer is missing, repeated, or listed in the wrong stage.

## What the runner guarantees

The rules are in [ADR-0002](../adr/0002-shared-interface.md).

- **`finally` always runs:** after an allowed, blocked, failed, or cancelled request.
- **A failing layer leaves no trace in the request.** Each layer works on its own copy of the context, so a half-made change is dropped. Values in `metadata` must therefore be copyable.
- **Layers can't rewrite** the request ID, tenant, trace, or outcome.
- **The reply is fixed before `finally`,** so a `finally` layer can't change or block it.
- **Return only `result.reply` to the client.** `result.context` is internal: it can hold a blocked reply or restored personal data.
- **Logs name the exception type only,** never its text, which may contain prompt content.

## Limits in v0.1

- Replies are returned whole. Streaming is designed in [ADR-0004](../adr/0004-streaming.md) and not implemented yet.
- A plain-`def` layer that times out keeps running in its thread; the pipeline moves on without it.
- Put `audit` last in `finally`: it records only the layers that ran before it.
- The audit log is a local file, with no rotation or tamper protection.
