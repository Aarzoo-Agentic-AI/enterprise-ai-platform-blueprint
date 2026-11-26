# AI Gateway: Extension Points

> All four work today, and the worked example runs.

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Provider** | `Provider`, `StreamingProvider` in `eap_contracts` | Mock provider; OpenAI, Groq, Anthropic, and Gemini, optional | OpenAI-compatible server, cloud model service, self-hosted model, a gateway product |
| **Router** | `Router.order(context, targets)` | The order in the config | Long prompts to a larger model, weights, cheapest first |
| **Limiter** | `Limiter.allow(key)` | In memory | Redis, or the limits of an API management product |
| **Key store** | `KeyStore.find(key_hash)` | A file of hashes | Identity & Access, a secrets manager |

```python
class Router(Protocol):
    async def order(self, context: Context, targets: Sequence[str]) -> Sequence[str]: ...


class Limiter(Protocol):
    async def allow(self, key: tuple[str, str]) -> bool: ...  # tenant, caller


class Caller(BaseModel):
    tenant_id: str
    principal_id: str
    may_send_system: bool = False


class KeyStore(Protocol):
    async def find(self, key_hash: str) -> Caller | None: ...
```

## Worked example: long prompts to a larger model

The code is in [reference/examples/](reference/examples/).

1. **Write the router**

   ```python
   class LongPromptRouter:
       """Puts the target with the larger context first when the prompt is long."""

       def __init__(self, large: str, over_chars: int) -> None:
           self.large = large
           self.over_chars = over_chars

       async def order(self, context: Context, targets: Sequence[str]) -> Sequence[str]:
           length = sum(len(message.content) for message in context.messages)
           if length <= self.over_chars or self.large not in targets:
               return targets
           return [self.large, *(name for name in targets if name != self.large)]
   ```

2. **Register it in code**

   ```python
   router = LongPromptRouter("large", over_chars=40_000)
   admit, gateway = load_gateway("gateway.yaml", providers, router=router)
   pipeline = Pipeline(pipeline_config, layers=[admit, ...], call=gateway)
   ```

3. **Add the target to the route**

   ```yaml
   # gateway.yaml
   routes:
     chat: { targets: [primary, large], zones: [internal], tenants: [acme] }
   ```

4. **Test it** with a short and a long prompt, a route without the large target, and the large target down.

**What a router can't do.** It may change the order or leave targets out. A name that isn't one of the route's targets, or an empty answer, is an error and the request fails. So a router can't reach a target the tenant or the zone doesn't allow.

## Adding a provider

Complete examples are the [hosted providers](../../providers/hosted/): one adapter for OpenAI and Groq, and one each for Anthropic and Gemini.

1. Put it in `providers/<name>/`, depending only on `eap_contracts` and its HTTP client.
2. Read the key from the environment when it is created. Never accept it in the config, and never print it.
3. **Turn off the SDK's own retries,** and give each call a timeout.
4. Turn errors into a `ProviderError` with a kind, and nothing else from the provider:

   | Kind | Use it for |
   |---|---|
   | `unavailable` | Can't connect, 5xx, overloaded |
   | `rate_limited` | 429 |
   | `auth` | 401, 403 |
   | `invalid` | 400, too long |
   | `refused` | Refused for safety reasons |

   A timeout is measured by the gateway.

   When a 400 can mean either "invalid" or "refused", both end the request, so use `invalid`. Do the same for anything unknown inside a reply: it may be a refusal.
5. Set `finish_reason` to `length` when the model's limit cut the reply off. A stream that ends without the service's end marker is an `unavailable` error, not a complete reply.
6. When streaming, send usage as early as the service allows, starting with one that names the provider and model, and close the connection when the generator is closed.
7. Don't follow redirects to other hosts.
8. Test it offline against a fake server: each kind of error, a stream that breaks, a stream that is closed early.

## Rules for plug-ins

- Depend only on `eap_contracts` and this package, never on another layer's package.
- Never log prompts, replies, keys, or a provider's error text.
- A limiter that can't decide raises; the layer then blocks the request. A key store that can't decide raises; the service then answers 500.
- A key store gets the hash of a key, never the key.
- Be safe for concurrent use: one instance serves many requests.
