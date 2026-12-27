# FinOps: Design

## Goals and non-goals

**Goals**
- Know what every request costs, also requests that were blocked or failed, and who it was for.
- Stop a tenant before the model call when it is over its budget, and warn before that.
- Keep prices in one place the operator owns, so a price change is a config change.
- Record cost as numbers only, never the conversation.

**Non-goals**
- Invoices or chargeback reports. The audit log has the data; reports are a tool of their own.
- The vendor's bill. This layer estimates from tokens and the operator's prices; the bill is what counts, and the two should be compared each month.
- Rate limits per minute. That is the gateway's admission check (`gateway.admit`).
- Forecasting and cost-aware routing code. Both are designed here; forecasting comes in v0.3, cost-aware routing in v0.4.

## Where it sits

The package provides two layers:

```text
pre:     gateway.admit → finops.budget_check → sanitization → guardrails.input
call:    gateway
post:    guardrails.output → sanitization.detokenize
finally: finops.meter → audit
```

- **`finops.budget_check` runs early,** right after admission: a request over budget is refused before any other layer spends time or money on it.
- **`finops.meter` runs in `finally`,** on every path. A reply blocked in `post` was already generated and paid for, and a model-based check can use tokens even when it blocks. It runs before `audit`, so the audit record has the cost.

## Components

```mermaid
flowchart LR
    subgraph pre
      B[finops.budget_check] -->|spent this month?| S[(Spend store)]
    end
    subgraph finally
      M[finops.meter] -->|price the tokens| C[Price catalog]
      M -->|add the cost| S
    end
    B -->|block / flag / allow| P[Pipeline]
    M -->|cost in metadata| A[audit]
```

| Component | Responsibility |
|---|---|
| **Price catalog** | Prices per model, per million input and output tokens, in one currency, with the date they were copied from the vendor. From `finops.yaml` |
| **Meter** | Reads the tokens the gateway recorded (`context.usage`), prices them, writes the cost to `metadata["finops.meter"]`, and adds it to the spend store |
| **Spend store** | Spend per tenant and month. In memory in v0.1, behind an interface, so a database or Redis can replace it |
| **Budget check** | Compares a tenant's spend this month with its budget: block over the limit, flag past the warning share |
| **Budgets** | Per tenant, from `finops.yaml`, with a default for tenants not listed |

## Data flow

```mermaid
sequenceDiagram
    participant P as Pipeline
    participant B as finops.budget_check (pre)
    participant G as AI Gateway
    participant M as finops.meter (finally)
    participant S as Spend store
    P->>B: context (tenant)
    B->>S: spent(tenant, this month)
    S-->>B: amount
    B-->>P: allow, flag (budget_warning), or block (budget_exceeded)
    P->>G: model call (if allowed)
    G-->>P: reply + usage (tokens, model)
    P->>M: context, on every path
    M->>M: price = tokens x catalog price
    M->>S: add(tenant, this month, cost)
    M-->>P: cost in metadata; allow, or flag if unpriced
```

**What the meter records** in `metadata["finops.meter"]`. The audit step copies `cost`, `currency`, `priced`, `route`, and `month` into the record's `cost` block, each checked for its form, so no other text can reach the audit log this way; the model is in the record already:

| Field | Example | Notes |
|---|---|---|
| `cost` | `"0.0000445"` | A decimal string, so no float rounding. `null` if the model has no price |
| `currency` | `"USD"` | One currency per catalog |
| `model` | `"mock-1"` | As the provider reported it |
| `priced` | `true` | `false` for a model missing from the catalog: shows up in the audit log, never as free |
| `route` | `"chat-standard"` | Only when a model was called, so the route was admitted; `null` otherwise |
| `month` | `"2026-11"` | The budget period, in UTC |

Allocation needs no extra data: the audit record has the tenant, the caller (the principal from the API key, an ID only), and the route. Spend per team or route is a sum over audit records.

## Configuration

```yaml
# finops.yaml
finops:
  currency: USD
  prices_as_of: 2026-11-25          # when the prices were copied; a reminder to check them
  prices:                           # per million tokens. EXAMPLE values, not any vendor's prices
    mock-1:  {input: 0.50, output: 1.50}
    example-large: {input: 3.00, output: 15.00}
  budgets:
    default: {monthly: 10.00}
    tenants:
      acme: {monthly: 100.00, warn_at: 0.8}
```

- **Prices are the operator's.** The repo ships example values only. Vendors change prices often, and a stale price in a reference repo looks like a fact. Copy the current ones from the vendor's pricing page, with the date.
- **Money is a decimal,** never a float. Costs per request are tiny, and floats add up rounding errors over millions of requests.
- **One currency per catalog.** Converting currencies is out of scope.
- **Months are calendar months in UTC.** A budget resets at 00:00 UTC on the first day.
- **Unknown settings are errors,** and so is a negative price or a `warn_at` outside 0 to 1, so a typo can't turn the budget off.

## Budgets

| Spend this month | Decision | Reason | What the client gets |
|---|---|---|---|
| Under `warn_at` of the budget | Allow | – | The reply |
| From `warn_at` up to the budget | Flag | `budget_warning` | The reply; the audit log shows the warning |
| At or over the budget | Block | `budget_exceeded` | **429**, code `insufficient_quota`, no retry |
| The tenant has no budget (not listed, and no `default`) | Allow | – | The reply; nothing is checked |

The check writes `metadata["finops.budget_check"]`: `spent`, `budget`, and `month`, as numbers. The audit record doesn't copy them; the reasons show the warning or the block. `budget_exceeded` is a shared name in `eap_contracts`, so the gateway's HTTP service turns a `pre` block with it into the 429 without depending on this package. The error message names no amounts.

**Why 429 with `insufficient_quota`:** it is what OpenAI-compatible clients already understand as "out of quota", and the application can show its own message. The general 403 policy message would hide the reason; a budget is not a security decision, so there is nothing to hide from the caller. The `x-should-retry: false` header says that retrying won't help until the month ends or the budget is raised. (Azure API Management answers a token quota with 403 instead; both exist, and this layer follows the OpenAI style of the gateway's API.)

**Requests at the same time can overshoot.** The check runs before the model call and the meter after it, so requests already running when a tenant reaches its budget still finish and are counted. The overshoot is at most what those requests cost. v0.1 accepts it, and says so. The fix is a **reservation**: the check holds an estimate (from the request's `max_tokens` and the price), and the meter replaces it with the real cost. Designed here, not built.

## What is counted

| Case | Counted | Notes |
|---|---|---|
| Allowed reply, whole or streamed | Tokens of the reply | From the gateway's usage |
| Blocked in `pre` | The request; cost 0 | No model call |
| Blocked in `post`, also partway through a stream | The tokens generated | Paid for, though the user didn't see it |
| The client leaves a stream early | The tokens up to then | The provider may bill a few more before it stops |
| A model fails and the gateway falls back | The model that answered | **Not counted:** tokens a failed first try may have used. A limit of v0.1 |
| Cloud guardrail or detector calls | Not counted | Their own bills. A v0.4 item, with the cloud adapters |
| Cached input tokens | As normal input | Some vendors price them lower, so the cost is overestimated. A v0.4 item |

## Cost-aware routing (designed, not built)

The gateway's routes already have tiers (light, standard, frontier). Two patterns use cost:

- **Cheapest first within a tier.** Order the targets of a route by price, so fallback goes to dearer ones only when needed.
- **Step down near the budget.** Past `warn_at`, send a tenant's requests to the route's lighter tier instead of blocking. Cheaper, but quality changes without the user knowing; the audit log must show it.

Both belong in the gateway's router hook, with prices from this layer's catalog. v0.4, after the Policy Engine.

## Forecasting (designed, not built)

The spend so far this month divided by the days so far, times the days in the month, is a simple forecast. Alert when it passes the budget, days before the budget is reached. Weekly patterns and growth make it wrong; a forecast is a warning, not a limit. v0.3.

## Patterns and trade-offs

| Pattern | How it works | Pros | Cons | Latency / cost |
|---|---|---|---|---|
| **Meter after, check before** (v0.1) | Check spend in `pre`; add the real cost in `finally` | Simple; exact costs | Requests at the same time overshoot | Two store calls per request |
| **Reservation** | Hold an estimate in `pre`, settle in `finally` | No overshoot beyond the estimate | Estimates are often far too high; held amounts must expire if a request never ends | Three store calls |
| **Limits at the vendor** | Spend limits in the vendor's console | Nothing to build | Per account, not per tenant; often alerts only | None |
| **A gateway product's budgets** | Budgets in tools such as LiteLLM's proxy | Ready-made | Ties budgets to that product; different limits per level | Its own |
| **Reports only** | Sum the audit log; no blocking | No risk of blocking users | Overruns are found afterwards | None per request |

## Decision guide

- **Block at the budget when** a tenant's overrun is someone else's cost, as with external customers or a fixed internal budget.
- **Only flag when** the work matters more than the cost, as with an internal support team. Watch the audit log instead.
- **Add reservations when** single requests are expensive (long contexts, large models), so the overshoot from requests at the same time is too large.
- **Use a shared spend store when** more than one copy of the service runs. With the in-memory store, each copy has its own count, so a tenant gets its budget once per copy.
- **Watch the `unpriced_model` flag** in the audit log: it means a route reaches a model the catalog doesn't have, so that spend isn't counted against any budget.

## Failure behavior

| Case | Result |
|---|---|
| The meter fails or times out | Flag (`layer_error`), because `finops.meter` is `open`: the user already has the reply. The cost of that request is missing, and the audit log shows why |
| The spend store is down at the budget check | Block (`layer_error`), because `finops.budget_check` is `closed`. A team that prefers availability builds it with `BudgetCheckLayer(..., fail_mode="open")` and accepts unchecked spend while the store is down |
| A model has no price | Flag (`unpriced_model`); its cost is `null` and isn't added to the budget. Blocking isn't possible here: the meter runs after the reply, and before the call nobody knows which model will answer |
| The month changes during a request | The cost counts in the month the meter runs |

## Threat notes

Collected here on the design day. The [platform threat model](../../governance/threat-model.md) groups them with the other layers' notes and ranks the ones that matter most; a test keeps the two word for word the same.

| Threat | Where it applies | Mitigation in this layer | Remaining risk |
|---|---|---|---|
| Denial of wallet: many or long requests run up the bill (OWASP LLM10, Unbounded Consumption) | Whole layer | Budgets per tenant, checked before the model; the gateway's request limit | Overshoot from requests at the same time; one tenant's budget is still spent |
| A tenant spends another tenant's budget | Budget check | The tenant comes from the API key, never from the request body | A stolen key |
| Many copies of the service, each with its own count | Spend store | A shared store in production | **High** with the in-memory store |
| A wrong or stale price | Catalog | `prices_as_of` in the config; compare with the vendor's bill each month | Costs are estimates until then |
| A model missing from the catalog looks free | Meter | `priced: false` and a flag, never cost 0 | Teams ignore the flag |
| Usage the provider reports wrongly, or not at all | Meter | Uses the provider's own counts, as the bill does | Streams cut off before usage arrives |
| Cost data reveals what users do | Audit | Numbers only: tokens, cost, model; never the text | Token counts hint at reply length |
| A budget check outage stops all traffic | Budget check | `closed` by default, `open` as a choice | Availability against cost control |

## Tooling landscape (as of 2026-11)

Public, verifiable facts only. Tools here are options to compare or plug in, not endorsements.

| Tool | Type | Fits which pattern | Notes |
|---|---|---|---|
| [LiteLLM proxy budgets](https://docs.litellm.ai/docs/proxy/users) | Open source | A gateway product's budgets | `max_budget` per proxy, team, team member, internal user, and virtual key; `budget_duration` resets it ("If not set, budget is never reset"). Spend per key is tracked. Budgets need a Postgres database. The error codes for an exceeded budget differ between its examples |
| [Azure API Management `llm-token-limit`](https://learn.microsoft.com/en-us/azure/api-management/llm-token-limit-policy) | Commercial | Limits in front of the model | Limits tokens per key, by rate (`tokens-per-minute`), by quota over a period (`token-quota`, `token-quota-period` from hourly to yearly), or both. Rate exceeded: 429; quota exceeded: 403. Counts tokens, not money |
| [Amazon Bedrock application inference profiles](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-create.html) | Commercial | Allocation at the vendor | Created "to track usage and costs when invoking a model", with tags for AWS cost allocation |
| [FOCUS](https://focus.finops.org/) | Open specification | Reports | The FinOps Foundation's format for billing data "across AI, cloud, SaaS, data center, and other technology vendors"; version 1.4. A natural format for exporting this layer's records later |

## References

- [AI Gateway design](../eap_gateway/design.md): usage, routes, tiers, and the admission check
- [Pipeline](../../pipeline/README.md): stages, the `finally` stage, and fail modes
- [OWASP Top 10 for LLM Applications](https://genai.owasp.org/llm-top-10/): LLM10:2025, Unbounded Consumption (LLM06 in the 2026 edition). How every layer maps to it: [governance/owasp-llm-top-10.md](../../governance/owasp-llm-top-10.md)
