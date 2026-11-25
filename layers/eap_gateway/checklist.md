# AI Gateway: Checklist

## Non-functional requirements

Targets to start from, not measurements. Replace them with your own numbers.

| Area | Target | Notes |
|---|---|---|
| Latency (p95 added by this layer) | 5 ms in the library; 20 ms as a service | Without the model and the other layers |
| Time to fall back | The target's `timeout_ms` at most | Users wait this long before the backup starts |
| Throughput | The sum of the providers' quotas | Usually the quotas are the bottleneck, not the gateway |
| Availability | Better than any single provider | Only with two targets that fail independently, and several gateway instances |
| Security | Provider keys in a secrets manager, rotated; TLS everywhere | v0.1 reads the environment and leaves TLS to a proxy |
| Multi-tenancy | Routes and limits per tenant | Tenant comes from the API key, never from the request |

## Risks and limits

| Risk or limit | Impact | Mitigation |
|---|---|---|
| Applications bypass the gateway | No layer protects them | Keys in the gateway only; block providers at the network |
| The gateway is down | All AI features are down | Several instances; health checks; plan for degraded mode |
| The backup behaves differently | Users get other answers; guardrails may fit it less well | Evaluate and approve every target |
| Both targets fail together | No help from fallback | Different providers or regions |
| Waiting for a timeout before every fallback | Slow replies in an outage | Circuit breaker |
| Limits are counted per instance | Real limits are higher | Shared limiter |
| A timed-out call is still charged | Cost isn't fully recorded | Compare with the provider's bill |
| Model settings such as `temperature` aren't passed on | Some clients need changes | Set them per target; extend the contract if needed |
| A reply cut off by the model's limit | Users act on half an answer, and a cut placeholder can't be restored | `finish_reason: "length"` says so, if the provider reports it: show it to the user; generous limits per target |
| A client that reads slowly keeps a model call open | Connections and model capacity run out | Connection and time limits at the proxy |
| A stream that breaks can't fall back | The user sees a partial reply | Clients should offer "try again" |

## Anti-patterns

- **Letting applications send provider and model names:** every model change becomes an application change, and approval can't be enforced. Use route names.
- **Retrying at every level:** an outage gets multiplied load. Retry in one place.
- **Falling back on every error:** bugs hide, and refusals turn into shopping for a model that agrees.
- **A cheaper, unevaluated backup:** users meet it exactly when things are already going wrong.
- **Falling back across zones:** an outage becomes a data transfer nobody approved.
- **Trusting a tenant header:** anyone can write one. Take the tenant from the key or the token.
- **One shared API key for all applications:** you can't revoke one, or tell who did what.
- **Passing provider errors to clients:** they can contain prompts, account names, or addresses.
- **Silently dropping parameters:** `max_tokens` disappears and the bill grows.
- **Logging request bodies at the gateway:** it becomes the largest store of prompts in the company.

## Production-readiness checklist

For teams taking this layer beyond the reference skeleton.

**Access**
- [ ] Provider keys only in the gateway, from a secrets manager, with rotation
- [ ] Direct access to providers blocked at the network
- [ ] One key or identity per application, with expiry and revocation
- [ ] Failed sign-ins limited at the load balancer
- [ ] Routes allowed per tenant and reviewed
- [ ] `system` messages allowed only for keys that need them

**Resilience**
- [ ] Every target approved, evaluated, and in the right zone
- [ ] Fallback tested by turning a target off, including while streaming
- [ ] Retries in one place only; SDK retries off
- [ ] `call_timeout_ms` above the sum of the target timeouts
- [ ] Circuit breaker and concurrency limits if traffic is high
- [ ] Several instances, with shared limits and a shared vault

**Service**
- [ ] TLS; body size and connection limits; timeouts for slow clients
- [ ] Load tested with streams that stay open
- [ ] Requests finish during a deployment
- [ ] Health check shows nothing sensitive

**Operations**
- [ ] Alerts on fallback rate, key errors, limits reached, and latency per target
- [ ] No prompts, replies, or keys in logs, traces, or error reports
- [ ] Provider retention and training settings checked per contract
- [ ] Runbook: a key leaked, a provider is down, a tenant is flooding
