# Providers

Adapters for model providers, behind one interface.

| Folder | What it is | Needs a key |
|---|---|---|
| `mock/` | Offline mock, the default for the demo and tests | No |
| `hosted/` | OpenAI and Groq today; Anthropic and Gemini are planned (Day 8D) | Yes |

## Mock

It returns predictable replies, whole or streamed, including fake personal data, unsafe content, and altered placeholder tokens, so every layer has something to act on. It can also act like a provider that is down, refuses, or cuts a reply off. Its streamed pieces split words and placeholders on purpose. Pick a scenario in code or with a marker in the prompt, such as `[mock:pii]`.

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
| The vendor's address, and which key it gets | Fixed in code by `kind`, so a changed config file can't send keys or prompts elsewhere |

**Errors.** Only the status of an error is used. Its text can repeat the prompt, so it isn't read.

| What happens | Kind | Next target? |
|---|---|---|
| Can't connect, 5xx, 404 (such as a retired model), Groq's 498, a redirect, a broken reply, a stream without its end marker | `unavailable` | Yes |
| 429, also when a quota or budget is used up | `rate_limited` | Yes |
| 401, 403 | `auth` | Yes |
| Other 4xx; an unknown reason for the end of a reply; an unknown error inside a stream | `invalid` | No |
| The model or the vendor's filter refuses | `refused` | No |

Unknown reasons and errors inside a reply count as `invalid` because they may be a new kind of refusal, and a refusal must never move to another model.

**Good to know**
- No retries and no redirects. The gateway decides what happens next.
- A reply cut off by `max_output_tokens` has `finish_reason: "length"`. Reasoning models spend part of that limit before they answer, so if it is too low, the reply can be empty.
- **Both vendors send the token counts at the end of a stream.** If it is stopped early, the audit log names the model but has no tokens. FinOps must not read that as free.
- Prompts are sent as they are, so put Sanitization before the gateway. `store: false` (OpenAI) doesn't turn off the vendor's abuse logs. See "What vendors may keep" in [PLAN.md](../PLAN.md#model-providers).
- Proxy settings in the environment are used. The connection to the vendor stays encrypted, unless the proxy's certificate is trusted on that machine.
- With debug logging on, the HTTP library logs the vendor's address and reply headers, but no prompts, replies, or keys.
- Call `aclose()` on each provider when the application stops.
- Text only: no tools, images, or reasoning text.

**Not tested against the real services.** The tests run offline against fake vendors; a check with real keys is planned (Day 8D). Vendor facts were checked on 2026-11-25.
