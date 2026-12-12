# 08 · FinOps

**Maturity:** 🟢 Reference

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

Synthetic requests and example prices ([details](../../benchmarks/results/finops.md)):

| Measured | Result |
|---|---|
| Costs against prices worked out by hand | 9 of 9 the same, through the pipeline and the audit record: small and large requests, two models, an unpriced model, and replies blocked before and after the model |
| A month of 10,000 small requests | Exactly 0.445; adding floats would give 0.4450000000000264 |
| A budget, one request at a time | Allowed, flagged, and blocked at the request worked out by hand |
| 20 requests at the same time, budget 0.0002 | All 20 allowed: 0.00089 spent, 0.00069 over. This is the overshoot the design accepts |

Time added to a pipeline with admission and the gateway, with a mock model that answers at once:

| Spend store | p50 | p95 |
|---|---|---|
| In memory | 0.09 ms | 0.61 ms |
| SQLite file on the same machine | 5.73 ms | 10.98 ms |

Almost all of the SQLite time is the meter's write, which waits for the disk on every request. One computer, one request at a time; compare the order of magnitude only.

## Use it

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

`finops.yaml` has the currency, the prices per million tokens with the date they were copied, and the budgets per tenant with a `default` ([configuration](design.md#configuration)). Enter your vendor's prices: the ones in this repo are examples.

**The application changes nothing.** The tenant comes from the API key, and the tokens from the gateway.

See it run with `uv run tasks.py demo`: each request shows its cost, and two cases are near the budget and over it. The example settings are in [reference/examples/](reference/examples/).

**What each side sees.**
- A tenant over budget gets 429 `insufficient_quota` from the HTTP service, with no amounts in the message. The budget resets at 00:00 UTC on the 1st.
- Operators see a `cost` block in every audit record (`cost`, `currency`, `priced`, `route`, `month`) and the `budget_warning` or `budget_exceeded` reason. Spend per team or route is a sum over the records.
- To raise a budget, change `finops.yaml` and restart. The spend so far is kept in the store.

**Spend shared by every copy of the service.** The default store is in memory, per process. Pass a shared one in code:

```python
budget_check, meter = load_layers("finops.yaml", store=SqliteSpend("spend.db"))
```

The SQLite store is in [reference/examples/](reference/examples/sqlite_spend.py); [extension-points.md](extension-points.md) shows how to write one for your database.

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | Components, data flow, budgets, what is counted, routing and forecasting designs, decision guide, threat notes, tooling landscape |
| [extension-points.md](extension-points.md) | How to plug in your own spend store or price source, with one worked example |
| [checklist.md](checklist.md) | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| [reference/](reference/) | Code, config, examples (including the SQLite spend store), and tests |

## Status and roadmap

- **Now:** both layers work in the pipeline, the demo, and the HTTP service: prices from the config, exact costs on every path, budgets per tenant and month, and an in-memory or SQLite spend store. Costs are checked against prices worked out by hand, and the time added is measured.
- **Next, for v0.1:** the threat notes go into the threat model on Day 14.
- **Later (v0.3):** reservations, cost-aware routing, forecasting, and counting failed attempts and cloud check calls.
