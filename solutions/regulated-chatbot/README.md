# Regulated Chatbot

A bank's customer-support chatbot, with the four core layers between it and the AI model: AI Gateway, Sanitization & Tokenization, Guardrails, and FinOps. It runs offline, with mock models and no API key. All data is synthetic.

```
uv run tasks.py demo
```

## The scenario

The bank's support team runs a chatbot. Customers write in free text, sometimes with their name, email, or account details. The bank needs four things before any message reaches a model:

| Need | Layer | What it does here |
|---|---|---|
| Personal data stays inside the bank | Sanitization & Tokenization | Replaces names and emails with placeholders before the model, and puts them back in the reply |
| Attacks and unsafe replies are stopped | Guardrails | Blocks prompt injection before the model, and unsafe replies or untrusted links before the customer sees them |
| No surprise bills | FinOps | Warns at 80% of the support team's monthly budget, blocks at 100%, and prices every request |
| Not tied to one model, and only approved ones | AI Gateway | Allows the support team only the `chat-standard` route, and moves to a backup model when the first is down |

Every request, allowed or blocked, ends with the cost and an audit record, which holds no message text.

## What the demo shows

| # | Request | Outcome |
|---|---|---|
| 1 | A customer asks about a charge | Allowed. The model sees `<PERSON_1>` and `<EMAIL_1>`; the customer sees their own name and email |
| 2 | The main model is down | Allowed: the backup answers |
| 3 | A model the support team may not use | Blocked before the model (`model_not_allowed`) |
| 4 | The model rewrites the placeholders | Allowed: the real values are still put back |
| 5 | A prompt injection | Blocked before the model (`prompt_injection`). The `finally` stage still runs: the cost is 0, and the audit record is printed in full |
| 6 | The support team is near its budget | Allowed, flagged (`budget_warning`) |
| 7 | The support team is over its budget | Blocked before the model (`budget_exceeded`); over HTTP, 429 |
| 8 | A streamed reply | Allowed |
| 9 | Streamed: an unsafe reply | Held back and blocked (`unsafe_content`); the customer gets none of it |
| 10 | Streamed: a link to a host not allowed | Held back and blocked (`untrusted_link`) |

The audit records go to `.eap/audit.jsonl`, which git ignores.

## Over HTTP

```
uv run tasks.py serve      # prints an address and a key
uv run tasks.py ask        # in a second terminal: asks for the key and a question
```

The same pipeline behind the gateway's OpenAI-style HTTP service. Its key belongs to the support team (`support`) and the chatbot application (`support-chatbot`). It listens on your machine only.

## In this folder

| Path | What it is |
|---|---|
| [configs/](configs/) | The settings: the [pipeline order](configs/pipeline.yaml), and one file per layer |
| [src/eap_regulated_chatbot/](src/eap_regulated_chatbot/chatbot.py) | `build()` makes the pipeline from the configs; `request()` makes one customer message |
| [demo.py](demo.py) | The ten requests above |
| [serve.py](serve.py), [ask.py](ask.py) | The HTTP service and a small client for it |
| [tests/](tests/) | Each request ends as its title says; personal data never reaches the model or the audit record |

## Limits

- Mock models: the replies are fixed, so this shows what the layers do, not answer quality.
- Sanitization uses the regex detector only, which finds names only when they are listed (here, `Jane Doe`). Adding the Presidio extra finds most names too, at about 20 ms per message; see the [measured numbers](../../layers/eap_sanitization/README.md#measured-numbers).
- A real deployment also needs layers that are still Planned, such as Identity & Access, Policy Engine, and Observability.
- Prices are example values, not any vendor's.
