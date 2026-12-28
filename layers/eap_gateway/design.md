# AI Gateway: Design

Everything described here is built, unless it says otherwise. All data shown is synthetic.

## Goals and non-goals

**Goals**
- Give applications one way to reach models, without provider keys or provider names.
- Keep working when a provider has an outage, within rules that are easy to audit.
- Decide which tenant may use which models, and how often.
- Stream replies.

**Non-goals**
- Checking content. That is Sanitization and Guardrails.
- Money: budgets, prices, and cost reports are FinOps. The gateway counts requests; FinOps counts tokens and cost.
- User sign-in. That is Identity & Access. v0.1 has a small stand-in: one API key per application.
- Tools called by the model. That is the Agent / Tool Gateway.
- Replacing a gateway product. See [Build or buy](#decision-guide).

## Components

```mermaid
flowchart LR
    App[Application] -->|route name| S[HTTP service<br/>optional]
    S --> P[Pipeline]
    P --> A[gateway.admit<br/>pre]
    A --> L[(Limiter)]
    P --> G[gateway<br/>call]
    G --> R[Router]
    R -->|targets in order| F[Fallback]
    F --> T1[primary]
    F -.->|on outage| T2[backup]
```

| Component | Responsibility | Swappable |
|---|---|---|
| **HTTP service** | Turns an API call into a pipeline request: who is calling, which route, size limits. Maps the result to a status code | Yes: use the library instead |
| **`gateway.admit`** | Blocks a request for a route the tenant may not use, or over the limit | By config |
| **Limiter** | Counts requests per tenant and caller | Yes |
| **Router** | Chooses the order of targets for one request, from the route's own targets only | Yes |
| **Fallback** | Tries targets in order and decides which errors allow the next one | No |
| **Provider** | Talks to one model. Gets the messages and the tools the model may call, never the tenant | Yes |

**A route** is what applications ask for. **A target** is one provider with one model, registered in code. **A zone** is a place or agreement under which data may be processed, such as `internal`, `eu`, or `vendor-a-contract`.

The fallback rules aren't swappable, because a plug-in there could quietly undo them.

## Data flow

```mermaid
sequenceDiagram
    participant P as Pipeline
    participant A as gateway.admit (pre)
    participant G as gateway (call)
    participant T1 as primary
    participant T2 as backup

    P->>A: process(context)
    A-->>P: allow, or block (model_not_allowed, rate_limited)
    Note over P: other pre layers
    P->>G: call(context)
    G->>G: route, access, router
    G->>T1: complete(messages)
    T1--xG: unavailable, or no answer in time
    G->>T2: complete(messages)
    T2-->>G: completion
    G-->>P: completion (provider, model, attempts)
```

**How the route is chosen.** The application's server, or the HTTP service, sets `metadata["gateway"]["route"]`. Without it, the default route is used. A value that isn't a known route is treated like a route the tenant may not use, with the same reason, so nobody can find out which routes exist.

**Access is checked twice:** in `gateway.admit`, to block early and cheaply, and again in `gateway`, so leaving `gateway.admit` out of the pipeline doesn't open every route.

**What is recorded.** The reply's usage says which provider and model answered, and how many targets were tried. The log has the target name and the kind of error, never the provider's error text, because it can repeat the prompt.

## Configuration

```yaml
# gateway.yaml
gateway:
  default_route: chat
  requests_per_minute: 60        # per tenant and caller
  targets:
    primary: { zone: internal, timeout_ms: 8000 }
    backup:  { zone: internal, timeout_ms: 8000 }
  routes:
    chat:
      targets: [primary, backup]  # tried in this order
      zones: [internal]           # every target must be in one of these
      tenants: [acme]             # or ["*"]
```

- **Targets are registered in code** by the same name, so a config file can't point the gateway at an unknown address: `Gateway(config, providers={"primary": ..., "backup": ...})`.
- **No keys in this file.** Each provider reads its key from the environment or a secrets manager.
- **Startup checks.** Unknown settings, a route without targets, a target without a provider, a provider that isn't in the config, and a target outside the route's zones are errors.
- **No tenant means no access.** `tenants` is required, so nothing is open by accident.

## Model tiers

Not every request needs the strongest model. Each tier is its own route, so models within a tier can change without changing an application.

| Tier | Route | Good for | Where it often runs |
|---|---|---|---|
| **Light** | `chat-light` | Classifying, extracting, short summaries, simple questions | Self-hosted, or a low-cost API |
| **Standard** (default) | `chat-standard` | Support chat, questions about documents, drafting | Managed API, or self-hosted |
| **Frontier** | `chat-frontier` | Complex reasoning, long documents, planning, difficult code | Vendor API, for approved tenants |

```yaml
gateway:
  default_route: chat-standard
  requests_per_minute: 60
  targets:
    light-a:    { zone: internal, timeout_ms: 5000 }
    light-b:    { zone: internal, timeout_ms: 5000 }
    standard-a: { zone: vendor-a-contract, timeout_ms: 15000 }
    standard-b: { zone: internal, timeout_ms: 15000 }
    frontier-a: { zone: vendor-a-contract, timeout_ms: 60000 }
  routes:
    chat-light:    { targets: [light-a, light-b], zones: [internal], tenants: ["*"] }
    chat-standard: { targets: [standard-a, standard-b], zones: [vendor-a-contract, internal], tenants: ["*"] }
    chat-frontier: { targets: [frontier-a], zones: [vendor-a-contract], tenants: [acme] }
```

**Who chooses the tier:**

| Option | How | When |
|---|---|---|
| **The application** (default) | Each use case has a fixed route | v0.1: predictable and easy to audit |
| **Rules** | The router orders or leaves out targets within one route, such as long prompts to a larger model | v0.1, through the router plug-in |
| **A small model** | Judges how hard the request is | Later: quality must be measured first, and users can steer the judge |
| **Start light, move up** | Asks a bigger model if the answer is weak | Later: needs a reliable quality check, and may pay twice |

**Rules**
- **Fall back within the tier.** Its targets should be of similar quality.
- **Never drop to a weaker tier silently.** Moving up is acceptable if the zone and the budget allow it, and the application agreed to it by using such a route.
- **Never move up after a refusal.** It is the same shopping as in the fallback rules.
- **Same protection for every tier:** sanitization, guardrails, and audit.
- **Limit the frontier tier** by tenant here, and by budget in FinOps.
- **Zones decide first, cost second.** A light model in a zone the data may not enter isn't an option.
- **Prove the choice.** Use the lowest tier that passes the tests for that use case (Evaluation).

Layers can use the light tier, too: a guardrail that asks a model "is this an attack?" rarely needs a frontier model.

## Fallback rules

| What happened | Next target? | Why |
|---|---|---|
| Can't connect, server error (5xx), overloaded, rate limited by the provider (429) | **Yes** | Another target may work |
| No answer within the target's `timeout_ms` | **Yes** | Same. The first provider may still charge for the reply |
| Our key was rejected (401, 403) | **Yes**, logged as an error | The user shouldn't suffer, and an operator must act |
| The request was invalid (400), or too long for the model | No | It would fail again, or be cut short silently |
| The provider refused for safety reasons | **No** | Trying the next model would be shopping for one that agrees |
| Any other exception | No | It may be a bug; failing is easier to notice than a hidden detour |
| A stream broke after its first text | No | The user has already seen part of the reply |
| The client left | No | Nobody is waiting |

- **No retry on the same target.** Retries at several levels multiply: with 3 tries in the application, 3 in the gateway, and 3 in an SDK, one request becomes 27 calls in the middle of an outage. **Turn off retries in provider SDKs.** For example, OpenAI's Python SDK retries twice by default and waits up to 10 minutes.
- **Time adds up.** Set the pipeline's `call_timeout_ms` above the sum of the targets' timeouts, or the last target never gets its turn.
- **Every target must be good enough.** A fallback model serves real users, so it needs the same approval, evaluation, and guardrails as the first. Otherwise an attacker can cause an outage to reach a weaker model.
- **Watch the fallback rate.** A backup that quietly takes all the traffic is an outage waiting to happen, and may cost more.

Providers report these as a `ProviderError` with a kind, so the gateway doesn't need to know each vendor's errors; the gateway measures timeouts itself. `Usage.attempts` counts the targets tried. Both are in the contracts.

## Streaming

- **Until the first text:** the same fallback rules. A target's `timeout_ms` is the time to its first text.
- **After the first text:** no fallback. If the stream breaks, the request ends as `error` and the user sees the configured message after the text so far.
- **Each target gets its own copy of the messages,** so one that failed can't have changed them.
- **The target is closed** when the pipeline stops reading, for example on a block or when the client leaves, so it doesn't keep generating.
- **Usage** is passed on as the provider sends it. A stream that stops early may have none (see [ADR-0004](../../adr/0004-streaming.md)).

## The HTTP service

A small FastAPI service that looks like the OpenAI Chat Completions API, so existing clients only change the address and the key. It gets any object with `run` and `stream`, so the package doesn't depend on the pipeline.

| Endpoint | What it does |
|---|---|
| `POST /v1/chat/completions` | Runs the pipeline. `model` is the route name |
| `GET /v1/models` | The routes this caller may use |
| `GET /health` | `ok`, with no details |

**Who is calling.** `Authorization: Bearer <key>`. A key maps to one tenant and one caller; only its SHA-256 hash is stored, for example in a [keys file](reference/examples/keys.yaml). That is enough for long random keys, not for passwords. Tenant and caller never come from the request body or other headers.

**What is accepted.** `model`, `messages` (text only), `stream`, and `stream_options.include_usage`. Anything else is refused with 400 and the name of the parameter. Roles `user` and `assistant` only: `system` and `developer` messages aren't scanned by Sanitization, so a key must be allowed to send them. `tool` messages and images come later. The key is checked before the body is read, and the body has a size limit (1 MB) and a time limit (10 seconds).

| Result | Status | Error code |
|---|---|---|
| Allowed | 200 | – |
| Wrong or missing key | 401 | `invalid_api_key` |
| Unknown parameter, bad body | 400 | `invalid_request` |
| Body too large | 413 | `request_too_large` |
| Body too slow | 408 | `request_timeout` |
| Blocked: route not allowed | 404 | `model_not_found` |
| Blocked: over the limit | 429 | `rate_limited` |
| Blocked: the tenant's monthly budget is used up (a `pre` layer such as `finops.budget_check` blocked with `budget_exceeded`) | 429 | `insufficient_quota` |
| Blocked: the audit log can't be written (a `pre` layer such as `observability.audit_gate` blocked with `audit_unavailable`) | 503 | `service_unavailable` |
| Blocked by another layer, or refused by the model | 403 (`on_block`) | `blocked` |
| No target answered | 502 (`on_error`) | `model_unavailable` |
| A failure in the service itself, such as the key store | 500 | `internal_error` |

Errors use the OpenAI shape, `{"error": {"message", "type", "param", "code"}}`, with the configured message and nothing from the provider. They carry `x-should-retry: false`, which OpenAI's SDKs obey, so a client doesn't add retries of its own. Every reply has an `x-request-id` that matches the audit log; a client can't choose it.

**When the client leaves,** the run is cancelled and the model is stopped, for whole and streamed replies. The audit log still gets its line.

**`finish_reason`** is `stop`, `length` if the model's limit cut the reply off, or `content_filter` if a layer stopped a stream.

**When streaming,** the service waits for the first piece before it answers. If the request has been blocked or has failed by then, the client gets the status above. Later, the status is already sent. After a block, the configured message follows as text, and the last chunk has `finish_reason: "content_filter"`. After a failure, the stream ends with an error event and without `data: [DONE]`, which ends every other stream.

**Not covered in v0.1:** `temperature` and other model settings (set per target in code), a limit on wrong keys, and `GET /v1/models` doesn't count against the request limit. Put a load balancer's limits in front.

## Patterns and trade-offs

| Routing pattern | How it works | Pros | Cons | Latency / cost |
|---|---|---|---|---|
| **Ordered fallback** (default) | First target that answers | Predictable; easy to test and audit | The backup is idle until it is needed | None unless the first fails |
| **Weighted** (not built) | 90% to one model, 10% to another | Try a new model safely | Two users get different answers | None |
| **Cost aware** (not built) | Cheapest target that is good enough | Saves money | "Good enough" must be measured | A lookup; saves model cost |
| **Latency aware** (not built) | The fastest target recently | Better response times | Can swing back and forth; needs shared state | A lookup |
| **Content based** (not built) | A classifier sends hard questions to a bigger model | Best quality for the money | The classifier can be wrong, or fooled | One more model call |
| **Hedging** (not built) | Ask two targets, use the first reply | Shortest waiting time | Pays twice; sends data twice | Doubles cost |

| Resilience pattern | v0.1 | Use it when |
|---|---|---|
| Timeout per target | Yes | Always |
| Fallback to another target | Yes | You have two approved targets |
| Circuit breaker: skip a failing target for a while | No | Traffic is high enough that waiting for each timeout hurts |
| Concurrency limit per target | No | Self-hosted models, or strict provider quotas |
| Queue and retry later | No | Batch work; never for chat |

| Rate limit by | Protects against | Where |
|---|---|---|
| Requests per minute | Loops, scripts, bursts | Gateway (v0.1) |
| Requests at the same time | Slow, long requests piling up | Gateway (documented) |
| Tokens or money | Expensive prompts | FinOps |

The v0.1 limit is a token bucket in memory, so each instance counts on its own. With several instances, the real limit is that many times higher until a shared limiter is plugged in.

## Deployment options

The patterns are compared in [deployment-patterns.md](../../architecture/deployment-patterns.md). For the gateway:

| Option | Keys are in | Choose it when | Watch out for |
|---|---|---|---|
| **Library**: pipeline and gateway inside the application | Each application | One application, or a prototype | Every application holds keys and can skip the layers |
| **Central service**: the HTTP service in front of the pipeline | The service only | Several teams or languages. **The usual choice** | A single point of failure: run several instances, with shared limits and a shared vault |
| **Sidecar** | Each sidecar | Strong isolation per application | Many copies to update |
| **In front of a gateway product**: the pipeline calls the product as one target | The product | You already run one | Fallback and retries in two places: turn one of them off |

## Decision guide

- **Build on this reference when** you need to understand the pattern, or your needs are small.
- **Use a gateway product when** you need many providers, a user interface, or high availability soon. Put this pipeline in front of it, with the product as one target, and keep Sanitization before it.
- **Consider your cloud's own gateway when** you are mainly on AWS or Azure. See [Compared with cloud gateways](#compared-with-cloud-gateways).
- **Choose one target per route when** no second model is approved. An honest error is better than an unapproved fallback.
- **Choose a second provider when** provider outages must not stop you. **Choose a second region of the same provider when** you want the same model and contract.
- **Choose the tier per use case when** tasks differ clearly. **Start with the standard tier when** you don't know yet, then test whether the light one is good enough.
- **Choose separate routes when** data needs different zones: `chat-eu` and `chat-us`, instead of one route that decides per request.
- **Avoid content-based routing when** you can't measure quality, or users could steer it to a weaker model.
- **Avoid hedging when** the data is sensitive: it doubles who sees it.

## Compared with cloud gateways

Checked against the linked pages on 2026-11-25. "Not described" means not described on those pages; the feature may exist. Only differences that are likely to last are listed.

| | This layer | [AWS Bedrock AgentCore Gateway](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.html) | [Azure API Management](https://learn.microsoft.com/en-us/azure/api-management/genai-gateway-capabilities) |
|---|---|---|---|
| **What it is** | Reference code that you run and own | Managed service | Managed service |
| **Where it runs** | Anywhere that runs Python | AWS | Azure, or [self-hosted](https://learn.microsoft.com/en-us/azure/api-management/self-hosted-gateway-overview) in some tiers, but managed from Azure |
| **Traffic** | Text chat | Models, MCP tools, agents | Models, MCP tools, agents |
| **When it tries another model** | Outages, with rules fixed in code. Never after a refusal | [Status codes and connection errors](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-rules-fallback.html) that you choose | [Priority groups and circuit breakers](https://learn.microsoft.com/en-us/azure/api-management/backends), with status codes that you choose |
| **Where data may go** | Every target of a route must be in the route's zones, checked at startup | You decide by which targets you list. A region check is not described | You decide by which backends you list. A region check is not described |
| **Limits** | Requests per tenant and caller. Tokens and cost are FinOps | [Token rates and connections](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-rate-limits.html), per caller, target, or model | [Token rates and quotas](https://learn.microsoft.com/en-us/azure/api-management/llm-token-limit-policy) per key that you define, and requests |
| **When the limiter fails** | Block by default | Allow by default | Not described |
| **Personal data** | Another layer: Sanitization replaces it with placeholders, and restores it in the reply | [Bedrock Guardrails](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-sensitive-filters.html) can block or mask it. Restoring is not described | Not described. [Content safety](https://learn.microsoft.com/en-us/azure/api-management/llm-content-safety-policy) checks for harmful content and attacks |

Both cloud gateways are far ahead in scale, availability, identity, monitoring, and support.

- **Use your cloud's gateway when** you are mainly on one cloud, or need agent traffic, token quotas, or an SLA soon.
- **Use this layer when** you want to study the pattern, must not depend on one cloud, or need fallback rules that are easy to audit.
- **Combine them when** you need both: run the pipeline first, with the cloud gateway as one target. That target needs your own [provider](extension-points.md). Let only one of the two do fallback, or a failure is retried at two levels. The zone check sees only the cloud gateway, so check the places behind it separately.

Refusals need care in all three. A provider that refuses with a normal reply looks like a success to a gateway, so no fallback starts. A provider that refuses with an error status can trigger fallback in a cloud gateway if that status is listed, so list only outages and rate limits. Here, a refusal error never counts as an outage.

## Failure behavior

| Case | Result |
|---|---|
| Over the limit | Block (`rate_limited`). Checked first, so guessing route names is limited, too |
| Route unknown, or not allowed for the tenant | Block (`model_not_allowed`) |
| The router fails, or chooses a target outside the route | `error`: `model_error` |
| The limiter fails | Block by default (`layer_error`). With a shared limiter, failing open is a reasonable choice for availability, but access checks must stay closed |
| Every target fails | `error`: `model_error`, or `model_timeout` if the pipeline's limit ends first |
| A target refuses | Block (`model_refused`), with no fallback. The client gets the same answer as for a block by a layer, also partway through a stream |
| A stream breaks after its first text | `error`; the text already sent stays |
| The service gets a request while shutting down | Finish running requests, refuse new ones |

## Threat notes

Collected here on the design day. The [platform threat model](../../governance/threat-model.md) groups them with the other layers' notes and ranks the ones that matter most; a test keeps the two word for word the same.

| Threat | Where it applies | Mitigation in this layer | Remaining risk |
|---|---|---|---|
| Provider keys stolen from the gateway | Service, providers | Keys from the environment or a secrets manager, never in config or logs | **High value target.** A process that is taken over has the keys. Use short-lived credentials where the provider offers them |
| An application bypasses the gateway | Network | Provider keys only in the gateway | Anyone can buy their own key: block providers at the network |
| A caller's API key is stolen | Service | Only hashes stored; one key per application, so one can be revoked | A stolen key works until then; add expiry and Identity & Access |
| Guessing keys | Service | Keys have 256 random bits | Failed attempts aren't limited: add a limit at the load balancer |
| A caller claims another tenant | Service | Tenant and caller come from the key only | A key given to two applications |
| A caller chooses an expensive or unapproved model | Routes | Route names only, allowed per tenant; same answer for unknown and forbidden | Wrong config |
| A user steers a rule or a judge to a weaker or more expensive tier | Router | The application chooses the tier by default; a router can use the route's own targets only | Rules and judges that read the prompt |
| A caller makes the gateway call another address (SSRF) | Targets | Addresses come from code, never from the request or the config | A provider adapter that follows redirects |
| Forced downgrade: an attacker overloads the first target to reach a weaker one | Fallback | Every target must meet the same bar; rate limits; fallback rate is recorded | Someone else's traffic can overload the provider |
| Refusal shopping | Fallback | A refusal never moves to the next target | Providers that refuse with a normal text: the output guardrails see it, the gateway doesn't. The hosted providers report marked refusals, and treat unknown endings as no reason to fall back |
| Data moves to an unapproved place during an outage | Fallback | Zones are checked at startup | Zones are only labels: they must match the contracts |
| Cost and denial of service: loops, huge bodies, slow clients | Service, admit | Request limit, body limit, timeouts; FinOps budgets | Many callers together; add limits at the load balancer |
| Personal data in `system` messages, which Sanitization skips | Service | Refused unless the key is allowed to send them | Keys that are allowed |
| Prompts in logs, traces, or errors | Service, providers | Error kinds only; access log has no bodies; provider error text is never passed on | HTTP libraries with debug logging; the provider's own logs and retention |
| A harmful or manipulated reply from a provider | Providers | Replies are untrusted text, and go through `post` layers | What the guardrails miss |
| A compromised SDK or gateway package | Dependencies | Few dependencies, pinned in the lockfile; no SDK in the core; the web framework is an extra that only the service needs | Supply chain of what is used |
| Someone changes routes or limits | Config | File under version control and review | Access to the deployment |
| Traffic is read on the way | Service | Binds to the local machine by default; TLS is left to a proxy | Deployments that skip the proxy |

## Tooling landscape (as of 2026-11)

Public, verifiable facts only. Tools here are options to use instead of, or behind, this layer, not endorsements. Features listed are those found on the linked pages; others may exist.

| Tool | Type | Fits which pattern | Notes |
|---|---|---|---|
| [LiteLLM](https://github.com/BerriAI/litellm) | Open source (MIT; its `enterprise` directory has its own license) | Central service or library | Documents fallbacks, cooldowns, retries, rate limits, and budgets |
| [Portkey Gateway](https://github.com/Portkey-AI/gateway) | Open source (MIT) | Central service | Documents fallbacks, load balancing, timeouts. Version 2.0 is marked pre-release |
| [Agent Router](https://theagentrouter.ai/), formerly Envoy AI Gateway | Open source (Apache-2.0) | Central service or Kubernetes | Documents provider fallback, model name virtualization, token limits |
| [Kong AI Gateway](https://developer.konghq.com/ai-gateway/) | Commercial, hosted control plane or on-premises | Central service | Documents failover and token budgets. Check which parts need a license |
| [Cloudflare AI Gateway](https://developers.cloudflare.com/ai-gateway/) | Commercial, hosted | Central service | Documents retries, model fallback, rate limiting |
| [AWS Bedrock AgentCore Gateway](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.html) | Commercial, managed | Central service | Documents model fallback, circuit breaker, rate limits, MCP tools and agents |
| [AWS guidance: multi-provider gateway](https://docs.aws.amazon.com/solutions/multi-provider-generative-ai-gateway-on-aws/) | Guidance with sample code | Central service | Runs LiteLLM on Amazon ECS or EKS |
| [Azure API Management](https://learn.microsoft.com/en-us/azure/api-management/genai-gateway-capabilities) | Commercial, managed or self-hosted | Central service | Documents token limits per consumer, load balancing, circuit breaker |

## References

- [ADR-0002: shared interface and runtime rules](../../adr/0002-shared-interface.md)
- [ADR-0004: streaming](../../adr/0004-streaming.md)
- [Deployment patterns](../../architecture/deployment-patterns.md)
- [OpenAI Chat Completions API](https://developers.openai.com/api/reference/resources/chat)
- [OpenAI Python SDK: retries and timeouts](https://github.com/openai/openai-python)
- [OWASP Top 10 for LLM applications](https://genai.owasp.org/llm-top-10/); how this layer maps to it: [governance/owasp-llm-top-10.md](../../governance/owasp-llm-top-10.md)
