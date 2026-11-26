# 08 · FinOps

**Maturity:** ⚪ Planned (design complete; code not built yet)

> Meters tokens and cost per request, and stops tenants that are over budget.

## Problem

A model bill grows with every token, and nobody sees it until the invoice. One team's script that loops overnight, or a customer who sends huge documents, spends the month's budget in a day, and the vendor's bill shows one account, not which tenant or team did it. Requests that were blocked can cost money too: a reply stopped in `post` was already generated.

## How it works

| | Example (synthetic) | Result |
|---|---|---|
| A request from `acme` | 56 input tokens, 11 output tokens on `mock-1` | Cost `0.0000445 USD`, recorded in the audit log and added to `acme`'s spend for 2026-11 |
| `acme` has spent 85 of its 100 USD | `warn_at: 0.8` | Allowed and flagged: `budget_warning` |
| `acme` has spent 100 of its 100 USD | | Refused before the model: 429, `insufficient_quota` |
| A model missing from the price list | | Counted with `priced: false` and flagged, never as free |

## Where it sits in the pipeline

The package provides two layers:

| | `finops.budget_check` | `finops.meter` |
|---|---|---|
| **Stage** | `pre` | `finally` (runs on every path) |
| **Typical position** | Right after `gateway.admit` | Before `audit`, so the audit record has the cost |
| **Default fail mode** | `closed`: without the spend, the budget can't be enforced | `open`: the user already has the reply; a missing cost is flagged |
| **Default timeout** | 100 ms | 100 ms |

## Key decisions

| Decision | Choice | Why | Alternatives |
|---|---|---|---|
| Where prices come from | The operator's `finops.yaml`, with the date they were copied | Prices change; a config change, not a release | Prices in code; a vendor's price API |
| Prices in this repo | Example values only | Stale real prices would look like facts | Today's vendor prices |
| Money | Decimal strings, one currency | No float rounding over millions of tiny amounts | Floats; several currencies |
| Over budget | Block with 429 `insufficient_quota` | OpenAI-compatible clients understand it; a budget isn't a secret | The general 403 policy message |
| Requests at the same time | May overshoot the budget a little; stated | Simple and exact | Reserve an estimate first (designed) |
| A model without a price | Counted as unpriced and flagged | A missing price must never look free | Count it as 0 |
| Spend store | In memory, behind an interface | Runs offline; a database replaces it | Redis or a database from the start |

The reasons and trade-offs are in [design.md](design.md).

## What it can't do

**It estimates; the vendor's bill decides.** Costs come from the tokens the providers report and the prices you enter. Fallback attempts that failed, cloud guardrail calls, and cheaper cached tokens aren't counted yet. Compare with the bill each month. See [Limits](checklist.md#risks-and-limits).

## Measured numbers

Not measured yet. The time the two layers add, and costs checked against prices worked out by hand, come with the code.

## How it will be used

> Built and tested; the measured numbers and the **Use it** section come next.

```python
from eap_finops import load_layers

budget_check, meter = load_layers("finops.yaml")
pipeline = Pipeline(config, layers=[..., budget_check, ..., meter, audit], call=gateway)
```

```yaml
# pipeline config: the order the layers run in
pre:     [gateway.admit, finops.budget_check, sanitization, guardrails.input]
call:    gateway
post:    [guardrails.output, sanitization.detokenize]
finally: [finops.meter, audit]
```

**The application changes nothing.** The tenant comes from the API key, and the tokens from the gateway.

To keep spend in a database instead of memory, see [extension-points.md](extension-points.md).

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | Components, data flow, budgets, what is counted, routing and forecasting designs, decision guide, threat notes, tooling landscape |
| [extension-points.md](extension-points.md) | How to plug in your own spend store or price source, with one worked example |
| [checklist.md](checklist.md) | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| [reference/](reference/) | Interface stub; the working code comes next |

## Status and roadmap

- **Now:** design complete; the code is a stub and isn't connected to the pipeline.
- **Next:** the price catalog and the meter, the budget check with an in-memory spend store, the config file, tests, the demo, and the time the layers add.
- **Later (v0.2):** reservations, cost-aware routing, forecasting, and counting failed attempts and cloud check calls.
