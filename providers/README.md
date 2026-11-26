# Providers

Adapters for model providers, behind one interface.

| Folder | What it is | Needs a key |
|---|---|---|
| `mock/` | Offline mock, the default for the demo and tests | No |
| `hosted/` | OpenAI, Groq, Anthropic, and Gemini | Yes |

## Mock

It returns predictable replies, whole or streamed, including fake personal data, unsafe content, a link to a host no allow list should have, and altered placeholder tokens, so every layer has something to act on. It can also act like a provider that is down, refuses, or cuts a reply off. Its streamed pieces split words and placeholders on purpose. Pick a scenario in code or with a marker in the prompt, such as `[mock:pii]`.

Never use the mock as a fallback for a real model: users would get fake replies.

## Hosted

**Optional. It sends prompts to the vendor you configure.** Use synthetic data only, unless your contract with the vendor covers more.

```python
from eap_gateway import load_gateway
from eap_provider_hosted import load_providers

providers = load_providers("providers.yaml")  # keys come from the environment
admit, gateway = load_gateway("gateway.yaml", providers)
```

| What | Where |
|---|---|
| Keys | The environment, such as a local `.env` (see [.env.example](../.env.example)). Never in YAML |
| Models | [providers.yaml](hosted/examples/providers.yaml) |
| Routes, zones, tenants | [gateway.yaml](hosted/examples/gateway.yaml), linked by the target names |
| The vendor's address, the key it gets, and the adapter | Fixed in code by `kind`, so a changed config file can't send keys or prompts elsewhere |

| `kind` | API | Key | Notes |
|---|---|---|---|
| `openai` | Chat Completions | `OPENAI_API_KEY`, as a bearer token | Sends `store: false` |
| `groq` | Chat Completions, same adapter | `GROQ_API_KEY`, as a bearer token | |
| `anthropic` | Messages, API version `2026-10-21` | `ANTHROPIC_API_KEY`, as a bearer token | System messages at the start become the `system` field; later ones stay in place |
| `gemini` | `generateContent` | `GEMINI_API_KEY`, in the `x-goog-api-key` header | System messages at the start become `systemInstruction`; a later one is `invalid`. The model name may only have `a-z`, `0-9`, `.`, and `-`, because it is part of the address |

**Errors.** Only the status of an error is used. Its text can repeat the prompt, so it isn't read.

| What happens | Kind | Next target? |
|---|---|---|
| Can't connect, 5xx (also Anthropic's 529, "overloaded"), 404 (such as a retired model), Groq's 498, a redirect, a broken reply, a stream that stops before its end | `unavailable` | Yes |
| 429; 402, when credit or billing runs out | `rate_limited` | Yes |
| 401, 403 | `auth` | Yes |
| Other 4xx; an unknown reason for the end of a reply; an unknown error inside a stream | `invalid` | No |
| The model or the vendor's filter refuses: OpenAI's refusal field or `content_filter`, Anthropic's `refusal`, Gemini's `blockReason` or a finish reason such as `SAFETY` | `refused` | No. The request ends as a block, which the HTTP service answers with 403 |

Unknown reasons and errors inside a reply count as `invalid` because they may be a new kind of refusal, and a refusal must never move to another model.

**Token counts in a stream.** If a stream is stopped early, the audit log keeps what was counted so far. FinOps must not read a missing count as free.

| Vendor | When the counts come |
|---|---|
| OpenAI, Groq | At the end only |
| Anthropic | Input at the start, output at the end. Cached input is added to the input count |
| Gemini | With the pieces. Thinking tokens are added to the output count |

**Good to know**
- No retries and no redirects. The gateway decides what happens next.
- A reply cut off by `max_output_tokens` has `finish_reason: "length"`. Models that think spend part of that limit before they answer, so if it is too low, the reply can be empty. The Anthropic models in the example always think.
- A refusal can come after some text of a stream. The request then ends as `refused`, and the user may already have seen that text.
- Some limits come back as a 400, which is `invalid`, so the gateway doesn't move on: a spend limit you set at Anthropic, and Gemini with billing turned off.
- Prompts are sent as they are, so put Sanitization before the gateway. See "What vendors may keep" in [PLAN.md](../PLAN.md#model-providers).
- Proxy settings in the environment are used. The connection to the vendor stays encrypted, unless the proxy's certificate is trusted on that machine.
- With debug logging on, the HTTP library logs the vendor's address and reply headers, but no prompts, replies, or keys.
- Call `aclose()` on each provider when the application stops.
- Text only: no tools, images, or reasoning text.

**Check against the real services.** It costs a little, on your own account:

```bash
uv run --env-file .env tasks.py live
```

It sends one short synthetic prompt to each provider in [providers.yaml](hosted/examples/providers.yaml) that has a key, once whole and once streamed, and prints only the result, the model, and the token counts. It never runs in the tests or in CI.

**Not yet run against the real services.** The tests run offline against fake vendors. Gemini is the least certain: its documentation moved during the build, and the pages read didn't show how errors look inside a stream. Vendor facts were checked on 2026-11-25.
