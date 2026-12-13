# Evaluation: Checklist

## Non-functional requirements

Targets to start from; replace them with your own.

| Area | Target | Notes |
|---|---|---|
| Run time of the offline gate | Under a minute for the three suites, on a laptop | Mock and test models answer at once; most time is building a pipeline per case |
| Repeatability | The same result on every run, for deterministic suites | A check that varies doesn't belong in a known-failures baseline |
| Coverage | Every layer that decides something has at least one suite | Start with Guardrails and Sanitization; add a suite with each new layer |
| Baseline changes | Each one a commit with its reason | The report shows each suite's number of checks, so a shrinking suite is visible |
| Reports | No case text, ever | IDs, counts, and error types only |
| Sample rate (designed) | 0 by default; set per tenant | Contracts and consent decide; keep retention short |
| Judge cost (designed) | Metered and capped by FinOps, on its own route | Repeats multiply it |

## Risks and limits

| Risk or limit | Impact | Mitigation |
|---|---|---|
| The suites are small and synthetic | Attacks and data they don't contain aren't checked | Grow them from incidents; add Red Teaming suites; sample live traffic (designed) |
| The same author wrote the cases and the rules | The cases are the easier ones | Cases from other people, public sets in the benchmarks, and live samples |
| Mock models | Answer quality isn't checked at all | Golden-answer suites when a real model is called ([design](design.md#answer-quality)) |
| Known failures can pile up | A long list makes a bad baseline look normal | Each with a reason; review the list with each release; fixes remove entries |
| A whole-pipeline check hides which layer changed | A new failure needs investigating | The benchmarks per layer, and the run's audit chain, which records each layer's decision per case |
| A judge varies and can be steered (designed) | Scores move without a change, or are pushed on purpose | Repeats, a margin, the answer quoted as data, agreement with people measured |
| Live samples hold missed personal data (designed) | A new store of sensitive text | Rate 0 by default, sanitized text only, short retention, deletion by request ID |

## Anti-patterns

- **Lowering the bar to ship:** a baseline changed in the same commit as the code it excuses, with no reason given.
- **Tuning on the suite:** rules or prompts written to make the listed cases pass. The suite then measures itself.
- **Printing the failing prompt in CI:** CI logs are kept long and read widely. Report the ID.
- **A judge as the only gate:** it varies and can be steered. Use exact checks first, and check the judge against people.
- **One pipeline for the whole run:** rate limits and budgets then decide the later cases.
- **Counting only:** a new miss hides behind a new catch. List failures by check.
- **Samples in the audit log:** the log becomes a store of prompts. Keep samples apart, linked by request ID.

## Production-readiness checklist

For teams taking this layer beyond the reference.

**Offline gate**
- [ ] Suites for every layer that decides something, built from your own prompts as well as synthetic ones
- [ ] The gate runs in CI and before every release, with `--strict`
- [ ] Baseline changes reviewed like code, each with its reason
- [ ] Suite files under the same access rules as the logs, if they hold real prompts
- [ ] Every incident becomes a case

**Answers (when a real model is called)**
- [ ] A golden-answer suite per use case, run against each new model, prompt version, and route
- [ ] A judge checked against people on a labeled sample, its agreement published with its scores
- [ ] The judge on its own route, budget, and zone; a different model from the one judged

**Live traffic (designed)**
- [ ] Sampling per tenant agreed with legal and privacy teams; 0 where contracts forbid it
- [ ] The sample store's access, retention, zone, and deletion by request ID set
- [ ] Alerts on score changes per tenant, route, and model version
