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

The demo is the [regulated chatbot](../solutions/regulated-chatbot/) reference solution, which builds a pipeline from the four core layers.

## Real-world example

An illustration with synthetic data, and the scenario of the [regulated chatbot](../solutions/regulated-chatbot/): a bank puts the pipeline between its support chatbot and the AI model, so no message reaches the model unchecked. A customer writes:

> I'm Jane Doe, jane.doe@example.com. Why was I charged $40?

| Step | What happens | Why the bank cares | Today |
|---|---|---|---|
| 1. Budget check | Is the support team within its AI budget? Yes | No surprise bills | **Built** (budgets per tenant and month; over budget: 429 `insufficient_quota`) |
| 2. Sanitization | The model will see `I'm <PERSON_1>, <EMAIL_1>. Why was I charged $40?` | Detected personal data isn't sent to the AI vendor | **Built** (regex: fixed formats and listed names) |
| 3. Input guardrails | Is it an attack? No | Stops tricks like "ignore all previous instructions" | **Built** (English rules, offline; [cloud checks](../layers/eap_guardrails/design.md#cloud-checks) are stubs) |
| 4. AI Gateway | Sends it to a model, or to a backup if that one is down | Not tied to one vendor | **Built** (with mock models, or four optional hosted vendors) |
| 5. Output guardrails | Is the reply safe? Yes | No harmful replies, leaked instructions, or untrusted links | **Built** (rules for the mock's marker, leaks, links, and declines; checked before release in streams) |
| 6. Detokenize | Puts the real values back into the reply | The customer sees a normal answer | **Built** |
| 7. Cost and audit | Records tokens, cost, and decisions, never the conversation | Evidence for auditors | **Built** (cost from example prices) |

If the message is an attack, step 3 blocks it: the model is never called, the customer gets a policy message, and step 7 still records the request.

The chatbot's own code stays small:

```python
result = await pipeline.run(context)  # the customer's message and the tenant
return result.reply  # the only text the customer sees
```

To add a check, the bank builds or installs a layer, registers it when creating the pipeline, and adds its name to the YAML. Other apps can use the same pipeline with different layers.

For the same kind of request in technical detail, see [reference-flow.md](../architecture/reference-flow.md).

## What's here

| File | What it does |
|---|---|
| [runner.py](src/eap_pipeline/runner.py) | `Pipeline`: `run` returns the whole reply, `stream` sends it in pieces |
| [layers.py](src/eap_pipeline/layers.py) | Runs one layer; applies its timeout and fail mode |
| [streaming.py](src/eap_pipeline/streaming.py) | Passes a streamed reply through the `post` layers |
| [state.py](src/eap_pipeline/state.py) | The state of one request, and `PipelineResult` |
| [config.py](src/eap_pipeline/config.py) | Reads the YAML layer order; rejects unknown keys and repeated layers |
| [call.py](src/eap_pipeline/call.py) | `DirectCall`: calls one provider, without routing or fallback. For tests and the simplest setups |
| [audit.py](src/eap_pipeline/audit.py) | `AuditLog`: one JSON line per request, with no raw content |

## Configuration

```yaml
pipeline:
  pre: [gateway.admit, finops.budget_check, sanitization, guardrails.input]
  call: gateway
  post: [guardrails.output, sanitization.detokenize]
  finally: [finops.meter, audit]
```

Optional keys: `call_timeout_ms` (default 30000), `on_block` and `on_error` (status and message template), and `messages` (your own templates). The pipeline refuses to start if a layer is missing, repeated, or listed in the wrong stage.

## Try it over HTTP

```
uv run tasks.py serve      # prints an address and a key
uv run tasks.py ask        # in a second terminal: asks for the key and a question
```

The service looks like the OpenAI API, so OpenAI's SDKs work with the printed address and key. It listens on your machine only, runs the regulated chatbot's pipeline with mock models, and makes a new key on every start. The rules are in the [gateway's design](../layers/eap_gateway/design.md#the-http-service).

## Streaming

```python
async with pipeline.stream(context) as stream:
    async for text in stream:
        send(text)
result = stream.result
```

- **Send every piece to the client.** If the request is blocked or fails, the last piece is the configured message. `stream.outcome` is None until then, so you can tell the two apart.
- **Use `async with`.** It stops the model and runs `finally` when the client leaves early.
- **The order of `post` layers matters.** The reply streams until the first layer that can't stream; from there it is buffered and arrives in one piece. Put such layers last.
- **Text already sent can't be recalled,** so a layer that must stop unsafe text holds it back until it is checked.
- **A layer that fails open** has its held-back text released, and the rest of the reply passes without it.

The rules are in [ADR-0004](../adr/0004-streaming.md).

## What the runner guarantees

The rules are in [ADR-0002](../adr/0002-shared-interface.md).

- **`finally` always runs:** after an allowed, blocked, failed, or cancelled request.
- **A failing layer leaves no trace in the request.** Each layer works on its own copy of the context, so a half-made change is dropped. Values in `metadata` must therefore be copyable.
- **Layers can't rewrite** the request ID, tenant, trace, or outcome.
- **The reply is fixed before `finally`,** so a `finally` layer can't change or block it.
- **Send the client only `result.reply`, or the pieces of a stream.** `result.context` is internal: it can hold a blocked reply or restored personal data.
- **Logs name the exception type only,** never its text, which may contain prompt content.

## Limits in v0.1

- A stream that ends early may be missing some token counts. The audit line then has `"stream_complete": false`.
- Streaming layers get a copy of the context for every piece, which costs time on long conversations.
- A plain-`def` layer that times out keeps running in its thread; the pipeline moves on without it.
- Put `audit` last in `finally`: it records only the layers that ran before it.
- The audit log is a local file, with no rotation or tamper protection.
