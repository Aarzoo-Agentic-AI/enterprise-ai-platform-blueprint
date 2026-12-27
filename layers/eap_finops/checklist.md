# FinOps: Checklist

## Non-functional requirements

Targets to start from. Where this repo has measured something, the number is in the notes; replace both with your own.

| Area | Target | Notes |
|---|---|---|
| Latency (p95 added by both layers) | 1 ms with the in-memory store; a few ms with a shared store | Two store calls per request: one in `pre`, one in `finally`. Measured: in memory p50 0.09 ms, p95 0.61 ms; SQLite file p50 5.73 ms, p95 10.98 ms, mostly the write ([results](../../benchmarks/results/finops.md)) |
| Throughput | Same as the pipeline | A shared store that locks per tenant can be the bottleneck for one busy tenant |
| Availability | The budget check fails closed; the meter fails open | A spend store outage stops traffic unless the check is set to `open` |
| Accuracy | Within a few percent of the vendor's bill | Compare every month; differences come from prices, cached tokens, and failed attempts. In this repo, costs match prices worked out by hand exactly; no real bill was compared |
| Overshoot | At most what the requests running at the budget's edge cost | Measured: 20 requests sent together on a budget of 0.0002 were all allowed, 0.00069 over. Add reservations if single requests are expensive |
| Multi-tenancy | Spend and budgets separate per tenant | The tenant comes from the API key |

## Risks and limits

| Risk or limit | Impact | Mitigation |
|---|---|---|
| Example prices in this repo | Costs are wrong until real prices are entered | Enter your vendor's prices and `prices_as_of`; review them monthly |
| In-memory spend store | Each copy of the service counts on its own; a restart forgets the month | A shared store for anything beyond one process |
| Requests at the same time | A tenant can go slightly over its budget | Reservations (designed); a lower budget than the real limit |
| Failed fallback attempts aren't counted | Costs are a little low during outages | Count attempts in the gateway (v0.4) |
| Cloud guardrail and detector calls aren't counted | Their cost is missing | Their own bills; v0.4, with the cloud adapters |
| Cached input tokens priced as normal input | Costs are a little high | Prices per kind of token (v0.4) |
| Streams cut off before usage arrives | Tokens of that request are missing | Providers that report usage per chunk; compare with the bill |
| Budget resets at the month in UTC | Tenants in other time zones see it reset in their day | State it to tenants |

## Anti-patterns

- **Pricing with floats:** tiny amounts add up rounding errors. Use decimals.
- **Counting an unknown model as free:** the missing cost never shows up. Mark it unpriced.
- **Trusting the tenant in the request body:** anyone can spend another tenant's budget. Take it from the key.
- **Metering only allowed requests:** blocked replies were paid for too. Meter in `finally`.
- **Blocking users the day budgets go live:** limits set from guesses block real work. Flag for a month, then block.
- **Treating the estimate as the bill:** prices change and vendors count differently. Compare every month.
- **Logging prompts to explain a cost:** the audit log then holds the conversation. Tokens and model are enough.

## Production-readiness checklist

For teams taking this layer beyond the reference skeleton.

**Prices**
- [ ] Prices entered for every model your routes can reach, with `prices_as_of`
- [ ] A monthly check of the estimate against the vendor's bill
- [ ] No `unpriced_model` flags in the audit log: every model a route can reach has a price

**Budgets**
- [ ] Budgets per tenant agreed with their owners, and a default for new tenants
- [ ] Watched with flags only before blocking
- [ ] The overshoot from requests at the same time measured, and reservations added if it's too large
- [ ] Tenants told what a 429 `insufficient_quota` means for them, and who raises a budget

**Operations**
- [ ] A shared spend store, backed up
- [ ] Fail modes chosen: what happens to traffic when the store is down
- [ ] Alerts at the warning share, so owners hear before users are blocked
- [ ] Reports per tenant, team, and route from the audit log
- [ ] No prompts or replies in cost records
