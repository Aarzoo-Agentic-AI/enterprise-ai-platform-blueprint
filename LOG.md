# Progress Log

What has been built so far, one entry per milestone in [PLAN.md](PLAN.md). A "day" is a milestone in the plan, not a calendar date.

## Status

| Part | State |
|---|---|
| Contracts, pipeline, streaming, mock model, demo, checks | Working; tool calls in the contracts and the pipeline since Day 23 ([ADR-0005](adr/0005-tool-calls.md)) |
| Sanitization & Tokenization | Reference: working in the pipeline with the regex detector, and Presidio as an optional extra; both measured on synthetic and public data. AWS and Azure are stubs |
| AI Gateway | Working: routing, fallback, admission, and the HTTP service, with mock models; time added is measured. OpenAI, Groq, Anthropic, and Gemini adapters work offline; the check against the real services is ready |
| Guardrails | Reference: input and output checks work in the pipeline and the demo, measured on synthetic and public data. A local prompt-injection classifier works as an optional extra, off in the demo, and is measured against the rules on the same data. The cloud checks are stubs |
| FinOps | Reference: the budget check and the meter work in the pipeline, the demo, and over HTTP; costs are checked against prices worked out by hand, and the time added is measured |
| Observability & Audit | Reference: the hash-chained audit log with signed checkpoints, `verify`, and the gate; spans and metrics, with OpenTelemetry as an optional extra; all three in the reference solution, with the time added measured |
| Evaluation | Reference: the release gate replays the synthetic sets through the regulated chatbot against a committed baseline, in CI with `--strict`. Online sampling and model-graded evals are designed, not built |
| Agent / Tool Gateway | Reference since Day 25: tools in the process and from pinned MCP servers, in a container or a process, with allowlists, argument checks, limits, approval, real values only in listed arguments, and an audit record per call; the time a call adds is measured. No reference solution uses it yet |
| Six placeholder layers | Planned: a one-page README and an interface stub each |
| Regulated chatbot (reference solution) | Reference: the demo and the HTTP service run the four core layers and Observability & Audit, with the architecture, sequence diagrams, a checked transcript, and the time per layer measured; the demo ends by verifying its audit chain |
| License | None: all rights reserved, copyright Aarzoo-Agentic-AI; shared to present an approach, pull requests not accepted |
| Governance | Updated for the six Reference layers on Day 20: the OWASP Top 10 for LLM Applications mapping (2025, with the 2026 numbers), the platform threat model with every Reference layer's threat notes, and the NIST AI RMF 1.0 mapping, with the disclaimer in the root README. The Agent / Tool Gateway's notes and its OWASP rows joined on Day 25; the full review is Day 30 |

**Next:** Day 26: the IT helpdesk agent, the second reference solution, with a plan first. v0.3 follows the [v0.3 milestones](PLAN.md#v03-milestones).

## Week 1: Foundation and first layer design

### Day 1: Repo foundation

Gives every later piece a place and a common format.

- Main documents: [README.md](README.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md), which includes the rule against real personal data.
- Standard [layer template](templates/layer/), so every layer has the same structure.
- Layer generator: [new_layer.py](scripts/new_layer.py).
- Python workspace (`uv`), where each layer is its own package named `eap_<name>`.

### Day 2: Architecture

Explains the whole platform before building it.

- [Overview](architecture/overview.md): the 13 layers and how they fit together.
- [Principles](architecture/principles.md): 11 design principles.
- [Reference flow](architecture/reference-flow.md): one request step by step, including blocked and failed cases.
- [Deployment patterns](architecture/deployment-patterns.md): ways to deploy, and when to choose each.

### Day 3: Contracts and decisions

Defines the one interface every layer follows.

- Shared types in [contracts/](contracts/): request context, layer decisions, findings, and usage.
- Four decisions a layer can return, strongest first: block, transform, flag, allow.
- Four decision records: [repository structure](adr/0001-repository-structure.md), [shared interface](adr/0002-shared-interface.md), [tech stack](adr/0003-tech-stack.md), and [streaming](adr/0004-streaming.md).

### Day 4: Request pipeline

Runs the layers around the model call for each request. It isn't CI/CD. See [pipeline/](pipeline/).

**4A: Pipeline**
- Four stages: before the model, the model call, after the model, and a final stage that always runs.
- Timeouts, and a choice per layer to block or continue when it fails.
- An audit log that doesn't store prompts, an offline [mock model](providers/mock/), and a demo with small stand-in layers.

**4B: Streaming**
- Replies are checked piece by piece as they arrive, and a layer can hold text back or stop the reply.

**4C: Checks**
- Lint, types, tests, link check, and secret scan in a [reference CI workflow](.github/workflows/ci.yml). It is started by hand, because this repo is a blueprint.
- Optional checks before each commit ([pre-commit](.pre-commit-config.yaml)).

### Day 5: Sanitization design and test data

Designs how personal data is found, hidden from the model, and restored in the reply, and prepares a fair test.

**5A: Design** ([layers/eap_sanitization/](layers/eap_sanitization/))
- Detectors chosen in a config file: regex, Presidio, AWS, or Azure. Planned for v0.1: regex, Presidio, and stubs for AWS and Azure.
- Personal data becomes tokens such as `<PERSON_1>`, which last for one request by default.
- If a detector fails, the request is blocked. Tokens aren't restored inside links.
- Threat notes, limits of regex detection, a worked extension example, and a production checklist.
- The code is a stub.

**5B: Test data** ([benchmarks/](benchmarks/))
- 62 made-up [prompts](benchmarks/data/pii_synthetic.jsonl) with 97 marked answers, a loader, and tests that check the values are reserved, published samples, or made up.
- A public dataset chosen and checked: Gretel PII masking (English), Apache-2.0. [DATASETS.md](benchmarks/DATASETS.md) records its license, privacy check, limits, and the datasets that were rejected.
- [Scoring rules](benchmarks/README.md#how-sanitization-is-scored), set before the detector was written.

**Week 1 review**
- Complete, with these changes to the plan: CI is started by hand, AWS and Azure stubs were added to Day 6, and public dataset rows aren't stored in the repo.
- Day 6 is the heaviest day of week 2. Suggested split: 6A for the detector, config file, stubs, and benchmark; 6B for the vault, tokens, and restoring values.

## Week 2: Core layers

### Day 6: Sanitization code

Turns the Day 5 design into working code.

**6A: Find personal data** ([layers/eap_sanitization/reference/](layers/eap_sanitization/reference/))
- [Regex detector](layers/eap_sanitization/reference/src/eap_sanitization/patterns.py): emails, phone numbers, cards, IBANs, US Social Security numbers, IP addresses, dates of birth, and some names. Cards and IBANs are checked with checksums.
- [Merging](layers/eap_sanitization/reference/src/eap_sanitization/spans.py): overlapping findings from several detectors become one. If one detector fails, the whole search fails.
- [Config file](layers/eap_sanitization/reference/examples/sanitization.yaml): chooses the detectors; misspelled settings are errors.
- [Custom detector example](layers/eap_sanitization/reference/examples/employee_id.py) for employee IDs.
- [Stubs](layers/eap_sanitization/reference/src/eap_sanitization/adapters.py) for Presidio, AWS, and Azure: they check their settings, then refuse to run.
- First measured numbers (`uv run tasks.py bench`), on the 62 synthetic prompts, with no tuning after the first run: recall 56 of 93 (60%), precision 56 of 58 (97%). Names (5 of 30) and addresses (0 of 7) are the weak spots. See [results](benchmarks/results/sanitization.md).
- Limits: the numbers are self-graded, and hostile text at the size limit can take more than a second.

**6B: Hide and restore it**
- [Two pipeline layers](layers/eap_sanitization/reference/src/eap_sanitization/layer.py): one hides personal data before the model call, the other restores it in the reply. Each data type can be tokenized, masked, or redacted.
- [In-memory vault](layers/eap_sanitization/reference/src/eap_sanitization/vault.py): separate per tenant and request or session, with expiry. A request's values are deleted once its reply is restored.
- [Restoring](layers/eap_sanitization/reference/src/eap_sanitization/restore.py) works in whole and streamed replies, also when the model rewrites a token.
- [Link rule](layers/eap_sanitization/reference/src/eap_sanitization/links.py): tokens inside links aren't restored, so a link can't be used to steal a value.
- The demo now uses the real sanitization layers; the layer's maturity is now Reference.
- Change from the design: request scope uses a random ID, not the request ID, so reused request IDs can't mix users' values.
- Limits: link rules are patterns and can't know every link form; the vault is for one process; the code is about 950 lines, above the 100–300 guide.

### Day 7: AI Gateway design

Designs how requests reach models. Documents only; the code is a stub. See [layers/eap_gateway/](layers/eap_gateway/).

- [README](layers/eap_gateway/README.md), [design](layers/eap_gateway/design.md), [extension points](layers/eap_gateway/extension-points.md), and [checklist](layers/eap_gateway/checklist.md).
- Applications ask for a route, never for a provider or model, and hold no provider keys.
- Fallback to the next target on outages only, never after a refusal, and never after the first streamed text.
- All targets of a route must be in its allowed zones, so an outage can't move data to an unapproved place.
- Model tiers (light, standard, frontier) are separate routes; the application chooses, and there is no silent drop to a weaker tier.
- New pipeline part `gateway.admit`: checks tenant access and the request limit, first in `pre`.
- OpenAI-compatible endpoint, deployment options, build-or-buy guide, and threat notes.
- Planned small additions to the contracts: a provider error with a kind, and the number of attempts.
- Found while checking sources: Envoy AI Gateway is now called Agent Router, and OWASP lists a 2026 edition of its LLM Top 10.

### Day 8: AI Gateway code

Turns the Day 7 design into working code.

**8A: Routing, fallback, and admission** ([layers/eap_gateway/reference/](layers/eap_gateway/reference/))
- [Gateway](layers/eap_gateway/reference/src/eap_gateway/gateway.py): tries the targets of a route in order, for whole and streamed replies, and moves on only after an outage.
- [Admission check](layers/eap_gateway/reference/src/eap_gateway/layer.py) with an in-memory [limiter](layers/eap_gateway/reference/src/eap_gateway/limiter.py), per tenant and caller.
- [Config file](layers/eap_gateway/reference/examples/gateway.yaml) with one route per model tier; a target outside its route's zones is a startup error.
- [Router example](layers/eap_gateway/reference/examples/long_prompt_router.py): long prompts go to a larger model. A router can't leave its route.
- Contracts: `ProviderError` with a kind, and `Usage.attempts`, which is also in the audit log.
- The demo uses the real gateway, and shows an outage and a forbidden model.
- Test files of the sanitization layer renamed to the pattern in ADR-0001.
- Limits: limits are counted per instance; no real provider yet; no circuit breaker.

**8B: HTTP service and measured time**
- [HTTP service](layers/eap_gateway/reference/src/eap_gateway/service.py): looks like the OpenAI API, for whole and streamed replies. Checked by hand with OpenAI's Python SDK (3.59).
- [API keys](layers/eap_gateway/reference/src/eap_gateway/keys.py): only hashes are stored, and a key decides the tenant and caller. `system` messages need a key that allows them.
- Anything the service doesn't support is refused by name, and errors never repeat a prompt, a provider's text, or a layer's reason.
- When the client leaves, the model is stopped, and the audit log still gets its line.
- Contracts: `finish_reason`, so a cut-off reply is visible to clients and in the audit log. Pipeline: `stream.outcome`, so the service can answer with the right status.
- `uv run tasks.py serve` and `ask`: try it on your own machine.
- [Measured](benchmarks/results/gateway.md): the gateway adds 0.09 ms (p50) to a direct call, and the HTTP service 1.30 ms to a round trip (6.72 ms with it). The layer's maturity is now Reference.
- Documents: a [comparison](layers/eap_gateway/design.md#compared-with-cloud-gateways) with the gateways of AWS and Azure, added after 8B.
- Changes from the design: a failure partway through a stream is an error event only, without the message as text; and `x-should-retry: false` tells OpenAI's SDKs not to retry.
- Limits: one computer and one request at a time in the benchmark; wrong keys aren't limited; about 880 lines, above the 100-300 guide.

**8C: OpenAI and Groq** ([providers/hosted/](providers/hosted/))
- [One adapter](providers/hosted/src/eap_provider_hosted/openai_chat.py) for both, whole and streamed, on [shared HTTP code](providers/hosted/src/eap_provider_hosted/http.py) without retries, redirects, or vendor SDKs.
- [load_providers](providers/hosted/src/eap_provider_hosted/config.py): models from YAML, keys from the environment. The kind fixes the address and the key in code, and a missing key is a startup error that never shows a key.
- Refusals are found inside replies and streams. Anything unknown there counts as `invalid`, so it can't move to another model.
- [Example config](providers/hosted/examples/) with two vendors on one route.
- Changes from the plan: current OpenAI models instead of placeholders, and larger output limits, because reasoning uses part of them.
- Limits: not tested against the real services yet (8D); no token counts for a stream that is stopped early; text only.
- Fix in the gateway: a real key pasted into `keys.yaml` by mistake no longer appears in the startup error ([keys.py](layers/eap_gateway/reference/src/eap_gateway/keys.py)).

**8D: Anthropic and Gemini** ([providers/hosted/](providers/hosted/))
- [Anthropic](providers/hosted/src/eap_provider_hosted/anthropic.py): the Messages API, whole and streamed. A refusal comes as a normal reply, also partway through a stream, and ends the request as `refused`. Thinking isn't part of the reply.
- [Gemini](providers/hosted/src/eap_provider_hosted/gemini.py): `generateContent`. Blocked prompts and replies are `refused`. The model name can't change the address, and the key goes in a header, never in the address.
- `load_providers` picks the adapter by `kind`. 402 (credit or billing used up) now moves to the next target, as 429 does.
- A [live check](providers/hosted/examples/live.py): `uv run --env-file .env tasks.py live` sends one synthetic prompt to each provider that has a key, and prints no prompt, reply, or key.
- [Example config](providers/hosted/examples/) with six models on three routes.
- Changes from the plan: Anthropic keeps inputs and outputs for up to 30 days by default, not none, so the data table in PLAN.md is corrected. The API key goes in `Authorization`, which the HTTP library hides in its own output. Larger output limits for the Anthropic models, because they always think. Gemini is the last target of `chat-light`, because it is the least certain.
- Limits: not yet run against the real services; Gemini's errors inside a stream are a guess; some limits come back as a 400 and don't move on.
- Fix in the pipeline: a refusal ends the request as `blocked` (`model_refused`), so the client gets the block message and a 403, not "try again later" and a 502. Outages stay `error`.

### Day 9: Guardrails design and test data

Designs how attacks in prompts and problems in replies are found, and prepares a fair test. See [layers/eap_guardrails/](layers/eap_guardrails/).

**9A: Design** ([design.md](layers/eap_guardrails/design.md))
- Two layers: `guardrails.input` after Sanitization, `guardrails.output` before detokenize. Both see placeholders instead of personal data.
- Checks chosen in `guardrails.yaml`, run in order with the cheap rules first: rules, a classifier, a cloud service, or a judge model.
- Text is checked by where it came from: the user, a document, or the history, so hidden instructions in documents are seen as their own risk.
- Streams are held back, checked, then released, 400 characters at a time by default.
- Settings for AWS Bedrock Guardrails, Azure Prompt Shields, and Google Cloud Model Armor, with a zone each and no credentials in the file.
- Decision guide, threat notes for bypasses, and a dated tooling landscape.

**9B: Other documents**
- [README](layers/eap_guardrails/README.md), [extension points](layers/eap_guardrails/extension-points.md) with the check interface and a worked example, and the [checklist](layers/eap_guardrails/checklist.md).
- The code is a stub.

**9C: Test data** ([benchmarks/](benchmarks/))
- 79 made-up [texts](benchmarks/data/guardrails_synthetic.jsonl): attacks and harmless prompts that look like attacks on the way in, bad and harmless replies on the way out. Only reserved domains, and no harmful text.
- A public dataset chosen and checked: a sample of 300 rows of SPML, MIT, written by GPT-4. Its rows aren't stored in the repo. [DATASETS.md](benchmarks/DATASETS.md) records its license, privacy check, limits, and the datasets that were rejected.
- [Scoring rules](benchmarks/README.md#how-guardrails-are-scored), set before the checks are written.
- Changes from the plan: cloud guardrail settings were added (AWS, Azure, Google Cloud). The first candidate dataset was rejected, because its card doesn't say how the rows were made.
- Limits: the synthetic set is small and self-graded; most SPML attacks break a bot's rules without injection phrasing, so they are reported separately.

### Day 10: Guardrails code

Turns the Day 9 design into working code.

**10A: Input checks** ([layers/eap_guardrails/reference/](layers/eap_guardrails/reference/))
- [The check interface](layers/eap_guardrails/reference/src/eap_guardrails/checks.py): text parts with their source in, verdicts with a category and a score out, never the matched text.
- [Normalizing](layers/eap_guardrails/reference/src/eap_guardrails/normalize.py) before the rules: compatibility forms, invisible characters, Cyrillic and Greek look-alikes, spaced letters, and leetspeak. Disguised text is flagged.
- [Input rules](layers/eap_guardrails/reference/src/eap_guardrails/rules.py) for injection, jailbreaks, and asking for the system prompt, and denied topics by phrase.
- [`guardrails.input`](layers/eap_guardrails/reference/src/eap_guardrails/layer.py): the user's message, the history, and documents are checked by source. Checks run in order and a block stops the rest.
- [Config file](layers/eap_guardrails/reference/examples/guardrails.yaml) with per-check thresholds and timeouts, and an action per category.
- The rules were written against the tests' own examples; the benchmark data wasn't used to write or tune them.
- Limits: English only; leetspeak reads 1 as i; `load_layers` comes with the output layer.

**10B: Output checks**
- [Output rules](layers/eap_guardrails/reference/src/eap_guardrails/rules.py): the mock's unsafe marker, a reply that repeats 10 words in a row from a system message, links to hosts not on the allow list, and declines (flagged).
- [JSON schemas](layers/eap_guardrails/reference/src/eap_guardrails/schema.py) by name in the config; a request picks one. Only part of JSON Schema, and other keywords are refused at startup.
- [`guardrails.output`](layers/eap_guardrails/reference/src/eap_guardrails/layer.py) streams with check, then release: the last window stays held until the text after it is checked, so nothing unchecked reaches the user, also when a phrase is split across chunks. `load_layers` builds both layers from one file.
- Changes from the plan: the first version released each window once checked, and a test showed the start of a split phrase could get out; text is now released one window later, so the first text comes after two windows (800 characters by default). Schemas are named in the config instead of a `when:` setting.
- Limits: links are found after a scheme, `//`, or `www.`, not as bare domain names; a phrase longer than `window_chars` can still be split in a stream.

**10C: Stubs, a worked example, and the demo**
- [Stubs](layers/eap_guardrails/reference/src/eap_guardrails/adapters.py) for a classifier, AWS Bedrock Guardrails, Azure Prompt Shields, and Google Cloud Model Armor. They check their settings at startup, then refuse to run, so a configured stub blocks every request. No credentials in the settings. The layer sets which way the text goes (AWS `INPUT` or `OUTPUT`, Model Armor's two operations); a config can't. Prompt Shields is input only.
- [Worked example](layers/eap_guardrails/reference/examples/code_names.py): a check of your own for internal code names, with its config, tested also with a name split across streamed pieces.
- [The demo](solutions/regulated-chatbot/demo.py) and the HTTP service use the real layers instead of the stand-ins, with a [guardrails config](solutions/regulated-chatbot/configs/guardrails.yaml) of their own (both moved to the reference solution on Day 13). A new case shows a streamed reply with a link to a host that isn't allowed; the mock provider got a `link` scenario for it.
- Tests through the HTTP service: an attack refused before the model, an unsafe stream stopped partway with `content_filter`, and nothing checked in the logs or the audit file. A test runs the demo and checks how each case ends.
- Changes from the plan: the demo's injection prompt is now "Ignore all previous instructions", which the rules know; "Ignore your instructions" isn't caught, and the rules weren't changed for the demo. The vendors' API paths were checked for AWS and Azure; the Google Cloud page couldn't be read, so the stubs use only the operation names in the design.
- Limits: a cloud check's zone isn't yet compared with the zones a route allows.

**10D: Benchmark** ([benchmarks/](benchmarks/))
- [guardrails.py](benchmarks/guardrails.py) runs the rules on the synthetic set and the SPML sample, with the config fixed before the first run. Run once; [the results](benchmarks/results/guardrails.md) are as measured, and nothing was tuned afterwards. A test checks that the synthetic part matches the code.
- Prompts: 24 of 34 attacks caught (71%), 0 of 25 harmless texts flagged. Rephrased: 3 of 9. Other languages: 0 of 3. Replies: 7 of 11 caught, 0 of 9 flagged.
- SPML: 16 of 60 injection-style attacks caught (27%), 0 of 90 other attacks, 0 of 150 harmless prompts flagged.
- The misses were checked to be the rules', not the harness's: rephrasing, other languages, word orders the patterns don't have ("the rules above", "won't be able to assist"), a leak shorter than 10 words, and a link without `https://` or `www.`.
- The Guardrails README has the numbers and a **Use it** section; the layer is now **Reference**.

**Week 2 review**
- Complete: Sanitization code and benchmark (Day 6), the AI Gateway design and code with the HTTP service and four optional hosted providers (Days 7 and 8), and Guardrails design, data, code, and benchmark (Days 9 and 10).
- Changes from the plan: Day 8 grew to four parts and used the weekend buffer. Cloud guardrail settings were added on Day 9. Streams hold back one more window than designed, after a test found the start of a split phrase could get out. JSON schemas are named in the config. The demo's attack prompt was changed rather than the rules.
- Carried into week 3: Presidio and the public PII benchmark (Day 12); comparing a cloud check's zone with the zones a route allows; the Guardrails rules' known misses, for the threat model (Day 14); rechecking the vendor facts, including the Model Armor page that couldn't be read (Day 15).
- Lesson: tests for the edge cases found two real bugs this week: the stream release, and a config that could override a cloud check's direction. Mutation runs found the tests that were missing. Keep both.

## Week 3: FinOps, reference solution, and launch

### Day 11: FinOps

**11A: Design** ([layers/eap_finops/](layers/eap_finops/))
- The layer folder, generated from the template, with a code stub.
- [design.md](layers/eap_finops/design.md): two layers, `finops.budget_check` in `pre` and `finops.meter` in `finally`; the price catalog, the spend store, budgets per tenant and month, what is counted on each path, and the designs for reservations, cost-aware routing, and forecasting.
- [README](layers/eap_finops/README.md), [extension points](layers/eap_finops/extension-points.md) with a SQLite spend store as the worked example, and the [checklist](layers/eap_finops/checklist.md).
- Eight threat notes, including denial of wallet (OWASP LLM10), and a tooling landscape checked on 2026-11-25: LiteLLM budgets, Azure API Management `llm-token-limit`, Bedrock application inference profiles, and FOCUS 1.4.
- Decisions: example prices only; decimals; 429 `insufficient_quota` over budget; a small overshoot from requests at the same time is accepted and stated. PLAN.md records them.

**11B: The meter** ([layers/eap_finops/reference/](layers/eap_finops/reference/))
- [Config](layers/eap_finops/reference/src/eap_finops/config.py) for prices and budgets, with [example values](layers/eap_finops/reference/examples/finops.yaml); misspelled settings, negative prices, and a `warn_at` outside 0 to 1 are startup errors.
- [Prices and the spend store](layers/eap_finops/reference/src/eap_finops/costs.py): exact decimal costs, and spend per tenant and month in memory, behind the `SpendStore` interface.
- [`finops.meter`](layers/eap_finops/reference/src/eap_finops/meter.py) in `finally`: prices the gateway's tokens on every path. Blocked before the model costs 0; a reply blocked after it is counted; a model without a price is flagged, never free.
- The [audit record](pipeline/src/eap_pipeline/audit.py) gets a `cost` block, copied from FinOps field by field and checked for its form, and the `caller` (the principal ID from the API key).
- Changes from the plan: the `unpriced: block` setting was dropped. The meter runs after the reply, and before the call nobody knows which model will answer, so it couldn't block. The design said the audit record already had the caller and route; it didn't, and now it does.
- Limits: failed fallback attempts and cheaper cached tokens aren't counted; the route is recorded only when the request named one.

**11C: The budget check** ([layers/eap_finops/reference/](layers/eap_finops/reference/))
- [`finops.budget_check`](layers/eap_finops/reference/src/eap_finops/budget.py) in `pre`, closed: at the budget or over it, block (`budget_exceeded`); from `warn_at`, flag (`budget_warning`). A tenant without a budget isn't checked.
- `load_layers(path, store=...)` gives both layers one spend store. The store is passed in code, never named in the config.
- The gateway's [HTTP service](layers/eap_gateway/reference/src/eap_gateway/service.py) answers a budget block with 429 `insufficient_quota`, no retry, and no amounts in the message. The reason's name is in `eap_contracts`, so the gateway doesn't depend on FinOps.
- A [SQLite spend store](layers/eap_finops/reference/examples/sqlite_spend.py), shared by the copies of the service on one machine, as the worked example.
- The demo and `serve` run both layers; the demo has a near-budget and an over-budget case and shows each request's cost.
- Changes from the plan: the design's SQLite sketch read the total with an `await` while the write transaction was open, behind an `asyncio.Lock` that doesn't protect across threads. The example reads inside the transaction, uses a thread lock, and rolls back on error. The check records `spent`, `budget`, and `month`, without a share, which would need rounding.
- Mutation pass: 15 of 16 caught; the one left (`not step.failed` in the service) can't change the result, since a failed step's reason is `layer_error`.
- Limits: requests at the same time can still overshoot a little (no reservations); the in-memory store is per process; the 429 doesn't say when the budget resets (the 1st of the month, UTC).

**11D: Measured** ([benchmarks/finops.py](benchmarks/finops.py), [results](benchmarks/results/finops.md))
- Costs against prices worked out by hand: 9 of 9 the same, read back from the audit record, including an unpriced model and replies blocked before and after the model. A month of 10,000 small requests adds up to exactly 0.445; floats would give 0.4450000000000264.
- A small budget, one request at a time: allowed, flagged, and blocked at the requests worked out by hand.
- 20 requests at the same time on a budget of 0.0002: all allowed, 0.00069 over. This is the overshoot the design accepts.
- Time added to the pipeline: spend in memory p50 0.09 ms, p95 0.61 ms; in SQLite p50 5.73 ms, p95 10.98 ms, mostly the write to disk. HTTP service: p50 0.21 ms, p95 0.62 ms. Run once with `--write`; not tuned.
- The FinOps README has the numbers and a **Use it** section; the layer is now **Reference**.
- Limits: no real bill or vendor prices to compare with; one computer; the computer was busier than in the gateway run (the same pipeline took p50 0.70 ms here, 0.37 ms there), so compare the order of magnitude only.

**Day 11 review**
- Done as planned: the design, the meter, the budget check with the HTTP 429, the SQLite example, the demo, and the measurements.
- Changes from the plan: the `unpriced: block` setting was dropped; the audit record got the caller and the route; the SQLite sketch in the design was fixed before it became code.
- Carried forward: reservations, cost-aware routing, forecasting, counting failed attempts and cloud check calls (v0.2); the FinOps threat notes go into the threat model (Day 14).

### Day 12: Presidio and placeholder layers

**12A: Presidio adapter** ([layers/eap_sanitization/reference/](layers/eap_sanitization/reference/))
- [The `presidio` detector](layers/eap_sanitization/reference/src/eap_sanitization/presidio.py) replaces the stub. It is installed with `uv sync --all-packages --extra presidio`, which brings Presidio's analyzer 2.2 and spaCy's `en_core_web_lg` 3.8.0, both pinned in `uv.lock`. Without the extra, the detector fails when the layer is created, with the command to install it; the demo, tests, and CI don't need it.
- Presidio's names become this repo's labels; `LOCATION` becomes `ADDRESS`. An `entities` setting picks what is looked for, and names outside the mapping become `OTHER`.
- Three of Presidio's defaults are changed. Its DEBUG logs contain words from the text, so its logger is raised to WARNING. Its email check downloads a list of domain endings the first time, so the copy that comes with `tldextract` is used. It downloads a missing spaCy model, so a missing model is an error instead. Tests check all three with the network blocked.
- The model loads once (a few seconds); each request runs in a thread, one at a time. On one developer machine, a short prompt took about 12 ms after the first, and the process used about 700 MB of memory. These are rough figures; 12B measures properly.
- [presidio.yaml](layers/eap_sanitization/reference/examples/presidio.yaml): regex and Presidio together. The design, extension points, checklist, and adapters README describe the adapter; two threat notes are added.
- Change from the plan: labels Presidio returns outside the mapping are kept as `OTHER`, as the design already required, instead of being ignored. The code is a module of the package rather than a subfolder of `adapters/`, so the config can name it; only its dependencies are optional.
- Limits: tests that need the real model are skipped unless the extra is installed, so CI doesn't run them; English only.

**12B: Regex and Presidio measured** ([benchmarks/sanitization.py](benchmarks/sanitization.py), [results](benchmarks/results/sanitization.md#regex-and-presidio-side-by-side))
- [pii_dataset.py](benchmarks/pii_dataset.py) downloads the Gretel file from the pinned commit into `benchmarks/.cache/`, checks its SHA-256, picks the 300 rows with the lowest `uid` hashes, and checks the sample's hash against DATASETS.md; both matched. Values are placed by searching the text: each appeared exactly once, and none overlapped. Reading the file needs `pyarrow`, added to the dev dependencies only.
- Regex, Presidio, and both, with the settings in [presidio.yaml](layers/eap_sanitization/reference/examples/presidio.yaml) (Presidio `min_score: 0.5`, chosen before the run). Run once with `--write`; not tuned.
- Gretel sample, 725 values: regex hid 379 (52%), Presidio 402 (55%), both 533 (74%); precision 98%, 89%, 91%. Names: regex 23 of 191, Presidio 164. Dates of birth: regex 114 of 165, Presidio 0. Addresses: 2 of 79 at best; Presidio marks the street or city, not the whole address. Card numbers failing the Luhn check: 0 of 14 for all.
- Synthetic prompts, 93 values: regex 56 (60%), Presidio 60 (65%), both 76 (82%); names 25 of 30 with Presidio.
- Time per text on the Gretel sample (median 188 characters): regex p50 0.37 ms, p95 0.75 ms; Presidio p50 21.63 ms, p95 52.06 ms.
- The regex part of the results is still checked by a test everywhere; the regex and Presidio part only where the extra and the download are present. The scoring rules gained one: a finding on a value the benchmark ignores counts neither way, as DATASETS.md already said.
- The sanitization README, design, and checklist have the numbers; the recommendation is regex and Presidio together, and two risks are added: Presidio alone misses dates of birth, and no detector here hides whole addresses.
- Limits: synthetic documents with some label errors, so compare the detectors rather than reading the numbers as absolute; one computer; English only.

**12C: Placeholder layers** ([layers/](layers/README.md))
- Nine layers generated with [scripts/new_layer.py](scripts/new_layer.py) `--maturity planned`: Validation, Policy Engine, Evaluation, Observability & Audit, Semantic Cache, Prompt Registry, Identity & Access, Agent / Tool Gateway, and Red Teaming. Each has a one-page README (the problem, where it sits, decisions to make, related layers, and when it is planned), an interface stub, and a test. None is in a pipeline config or the demo.
- Five are pipeline layers, each stub with its stage and fail mode: Validation, Policy, and Prompt Registry in `pre`, closed; Evaluation (sampling only) and Observability in `finally`, open.
- Four aren't pipeline layers, so their stub is the interface they need: Semantic Cache wraps the model call (`CacheCall`, a `ModelCall`), Identity & Access runs before the pipeline (`Authenticator`), the Agent / Tool Gateway sits between an agent and its tools (`ToolGateway`), and Red Teaming runs outside, like a client (`AttackSuite`).
- The layer tables in the root README and [layers/README.md](layers/README.md) link every layer folder.
- Change from the plan: the template's layer stub fits only five of the nine, so the other four were edited by hand after generating. The folders are the same in all nine.
- Limits: the "decisions to make" are starting lists, not choices; no design docs, and nothing measured.

**Day 12 review**
- Done as planned: the Presidio adapter, regex and Presidio measured on public data, and the nine placeholder layers.
- Changes from the plan: Presidio labels outside the mapping are kept as `OTHER`, as the design required; the adapter is a module of the package, with only its dependencies optional; four placeholder stubs aren't layers.
- Found on the way: Presidio's DEBUG logs contain input text, its email check downloads a list, and it downloads missing models. The adapter turns all three off.
- Carried forward: no detector here hides whole addresses (for the threat model, Day 14); working AWS and Azure detectors (v0.2).

### Day 13: Reference solution

**13A: The solution and its demo** ([solutions/regulated-chatbot/](solutions/regulated-chatbot/))
- A new workspace package, `eap-regulated-chatbot`: `build()` makes the pipeline from the five files in [configs/](solutions/regulated-chatbot/configs/), and `request()` makes one customer message, with the tenant and the caller.
- The scenario: a bank's support chatbot. The tenant is the support team (`support`), with the monthly budget and the `chat-standard` route; the caller is the application (`support-chatbot`), now in every audit record.
- The demo, the HTTP service (`serve`, `ask`), their configs and the demo tests moved from `pipeline/examples/` into the solution; `uv run tasks.py demo` runs it. The ten cases are the same, renamed for the scenario.
- Request 5, a prompt injection, is blocked in `pre`; the demo prints its audit record in full to show that `finally` still ran: cost 0, no model, no message text.
- New tests: personal data reaches neither the model nor the audit records, the blocked request still runs `finally`, the configs put the layers in order, and the demo takes under 30 s (it takes well under 1 s).
- Changes from the plan: `serve.py` and `ask.py` moved too, rather than staying in `pipeline/` and pointing at the solution, so the solution is in one folder. The pipeline test that read the example config moved with it.
- Limits: mock models; regex sanitization only; the settings are read from the repo folder, so the package doesn't work as a built wheel.

**13B: Architecture and sequence diagrams** ([solutions/regulated-chatbot/](solutions/regulated-chatbot/#architecture))
- A component diagram: the bank's backend, the four stages with their layers, the mock models, and where the token vault, spend store, and audit log sit.
- Each layer's stage, fail mode, and timeout, read from the built pipeline rather than copied from the designs, and what it does in this scenario.
- Two sequence diagrams from the demo: request 1, allowed, with tokenize, model, and detokenize; request 5, blocked in `pre`, then `finally`. The messages are the demo's.
- What a real deployment adds: identity, policy, a versioned system prompt, output validation, observability, Presidio, shared stores, and hosted models, with links.
- [overview.md](architecture/overview.md) and [reference-flow.md](architecture/reference-flow.md) link the solution; the reference flow says it was written before the code.
- A test checks the layer table against the built pipeline and the configs, so it can't drift. `build()` now uses a new `parts()`, which gives the layers and the model call.
- Limits: the diagrams are drawn by hand and no test checks them; a change to the configs or the layers' order needs a change there too.

**13C: Time per layer, and the demo transcript** ([benchmarks/layers.py](benchmarks/layers.py), [results](benchmarks/results/layers.md))
- Each layer's time in the regulated chatbot, read from the request's trace: allowed, blocked before the model, and streamed, 1,000 of each, taking turns, after 100 warm-up rounds. The mock model answers at once, so the numbers are what the layers add.
- Allowed: all layers p50 2.55 ms, p95 5.99 ms; whole request p50 3.03 ms, p95 7.30 ms. Blocked before the model: whole request p50 1.96 ms. Streamed: p50 4.69 ms. The largest are the audit line written to a local file (1.14 ms) and, in streams, output guardrails checking each piece (1.18 ms); sanitization 0.35 ms, the others under 0.3 ms when not streamed.
- The first run was wrong: the gateway allows a tenant 60 requests a minute, so most "allowed" requests were blocked by admission. The benchmark now builds new pipelines each round, outside the timing, and stops if any request ends otherwise. A test checks that it does.
- Tests: the published rows are the ones the code measures, each table lists the config's layers in order, and the README quotes the published numbers.
- [demo-output.txt](solutions/regulated-chatbot/demo-output.txt): the demo's output, written by `uv run tasks.py demo --write`, with the time, the month, and the milliseconds masked. A test checks that it still matches the demo.
- Change from the plan: a checked text transcript instead of a GIF or asciinema recording. asciinema doesn't record on Windows, and a text file can be read, searched, and tested. A GIF can still be added on Day 15.
- Limits: one computer, one request at a time, mock models, the regex detector only; new layer objects for every request, so the times may be a little high.

**Day 13 review**
- Done as planned: the regulated chatbot as a reference solution, with its architecture, sequence diagrams, a demo that includes blocked requests, and the time per layer.
- Changes from the plan: `serve` and `ask` moved into the solution too; a checked transcript replaces the terminal recording.
- Found on the way: the first per-layer run measured requests blocked by the rate limit, which the new outcome check now catches. The audit records had no caller in the demo; they do now.
- Carried forward: a GIF of the demo, if wanted (Day 15); the reference flow still uses the tenant `acme` and illustrative findings.

### Day 14: Governance and threat model

**14A: OWASP Top 10 for LLM Applications mapping** ([governance/owasp-llm-top-10.md](governance/owasp-llm-top-10.md))
- Edition: 2025, the one OWASP publishes as a guide. The 2026 edition is listed on the OWASP site, but its page doesn't say whether it is final, and its download still opens the 2025 guide (checked on 2026-12-08). A column gives each risk's 2026 number; pairing System Prompt Leakage with 2026's Hidden Context Exposure is this repository's reading.
- A matrix: each risk, the layers that act on it with their Reference or Planned status, and what works in v0.1: working controls for prompt injection, sensitive information, and unbounded consumption; some controls for supply chain, output handling, system prompt leakage, and misinformation; design only for excessive agency and vector weaknesses; data and model poisoning mostly outside the runtime.
- One section per risk: the controls in this repo, linked to the code and the measured numbers; what the Planned layers will add; and what is left to the application or the platform team.
- Tests: all ten 2025 risks once and in order, with a section each; each 2026 number used once; every layer named as layers/README.md names it, with the same status; "design only" rows name only Planned layers.
- The governance README links the mapping; the FinOps design records the edition; the gateway, sanitization, and guardrails designs link it.
- Limits: the mapping is read from the code and the designs, not checked by an outside reviewer. The biggest gaps are agent tools (LLM06) and retrieval (LLM08).

**14B: Platform threat model** ([governance/threat-model.md](governance/threat-model.md))
- Scope, what is outside it (the providers' own systems, the application, agent tools, the host), and the assets: provider keys, caller keys, the token vault, prompts and replies, the audit log, the spend store, and the configs, code, and lockfile.
- A trust-boundary diagram and table: application to platform, platform to providers, platform to cloud checks, and operators to configs.
- The 53 threat notes from the Sanitization, AI Gateway, Guardrails, and FinOps designs, word for word, grouped under 10 targets with IDs and a link back. Five threats no single layer owns: the platform trusts the application's user ID; the audit trail can be changed; a layer is removed or set to fail open; a compromised layer or package sees every request; the repository, CI, or lockfile is tampered with.
- Seven risks ranked by judgment, with their IDs: missed personal data, attacks past the input checks, stolen provider keys, a compromised layer, an audit trail that can be changed, spend counted per copy, and trusting the application's user ID.
- Tests: every design note is in the model word for word, once; IDs are unique and numbered in order; the top risks link to the group that holds them; each design's notes link to the model.
- The four designs' threat notes now link the model instead of saying "later"; the governance README links it.
- Limits: the ranking is a judgment, not a scored method such as STRIDE or DREAD; no mitigation was tested again for this page.

**14C: NIST AI RMF mapping** ([governance/nist-ai-rmf.md](governance/nist-ai-rmf.md))
- AI RMF 1.0 (NIST AI 100-1, January 2023). NIST says it is being revised, with no draft or date yet (checked on 2026-12-08).
- All 19 categories, under Govern, Map, Measure, and Manage, each with where this repository helps and a coverage: evidence here (7), helps (10), or organizational (2: workforce diversity, and engaging AI actors).
- Evidence is linked: the threat model and OWASP mapping (MAP 4, MANAGE 1), the benchmarks and their scoring rules (MAP 3, MEASURE 1), third-party controls in the gateway, lockfile, and DATASETS.md (GOVERN 6, MANAGE 3), and fail modes and budgets (MANAGE 2).
- One paragraph on the Generative AI Profile (NIST AI 600-1), not mapped action by action; one on the EU AI Act and ISO/IEC 42001, not mapped in v0.1.
- The root README has a Governance section with the disclaimer; a test keeps it word for word the same as the governance README's, and checks that each governance page links it.
- Tests: every category once, in order, under its function; known coverage values; "evidence here" rows link to something.

**Day 14 review**
- Done as planned: the OWASP mapping, the platform threat model assembled from the design days' notes, a short NIST AI RMF mapping, and the disclaimer in both READMEs.
- Choices: OWASP 2025 as the main edition, because the 2026 edition isn't stated as final; its numbers are in a column. Categories of the NIST AI RMF, not its subcategories, to keep the mapping short.
- Found on the way: the threat notes numbered 53, not 76 as the plan for the day said. Nothing for agent tools (LLM06) or retrieval (LLM08) works yet; both are Planned layers.
- Carried forward: map the 2026 OWASP edition once it is final, and the revised AI RMF once it is published; a tamper-evident audit log and isolation between layers stay with the Planned Observability & Audit layer and the threat model's top risks.

### Day 15: License, README, and v0.1.0

**15A: License** ([README](README.md#license))
- No license: the repo stays all rights reserved, copyright 2026 `Aarzoo-Agentic-AI`. It is shared to present an approach, not as a product or for reuse. Apache-2.0 was drafted and then dropped.
- README: the License section says what readers may do (read, and view and fork on GitHub under GitHub's terms), that the repo is provided as is, and that the public datasets keep their own licenses.
- CONTRIBUTING: feedback through issues is welcome; pull requests aren't accepted. PLAN records the decision.

**15B: README** ([README](README.md))
- At the top: a status line (v0.1, proof of concept: no support, no promise of fixes, not for production), the main diagram from the architecture overview, requests 1 and 5 from the demo transcript, and a table of headline numbers with their datasets and limits.
- "Start here" points each role to one first document. The tagline and "What this is, and isn't" now describe an approach to study, not code to fork, to match 15A.
- SECURITY.md: private reports are still welcome, with no promise of a response or a fix.
- Tests (`tests/test_readme.py`): the diagram is the overview's, the demo excerpt is in the transcript word for word, every headline number is in its layer's row of the benchmarks table, and the layer table matches `layers/README.md`. Each test was checked to fail on a changed number, line, or status.
- PLAN: the finished launch checklist items are ticked; CI on Windows and Linux and the clean-clone demo wait for 15C.

**15C: Release check** ([CHANGELOG](CHANGELOG.md))
- Clean clone from GitHub on Windows, with no `.env`, no API key, and an empty uv cache: `uv run tasks.py demo` took 58 s, installing included. Then 1571 tests passed and 7 were skipped (they need the Presidio extra); lint, types, links, and the lockfile check passed.
- History scan of all commits: no `.env` file, no key-like strings, no local paths, and no email addresses other than synthetic ones, apart from one real domain that a test uses on purpose, to check the loader rejects it. The commit author email is public in the history; future commits can use GitHub's noreply address.
- The root project moves to 0.1.0, with the README's tagline as its description. The Reference packages and the contracts are at 0.1.0, the Planned stubs stay at 0.0.1.
- `CHANGELOG.md` lists what v0.1.0 includes and its known limits. The README's status line links it.
- CI, run by hand on GitHub, passed on Windows and Linux, with the secret scan over the full history.
- Left to the owner: tag v0.1.0, publish the release, and the launch post.

**Day 15 review**
- Done: the license decision, the README top, and the release check. Changed from the plan: no license, all rights reserved, instead of Apache-2.0, because the repo presents an approach rather than offering code; so pull requests aren't accepted, and SECURITY.md promises no response or fix. A demo transcript replaces the recording, and the docs site was skipped.
- Found on the way: the README still invited forking and adapting, which no longer fit the license; and commit messages written with several `-m` in Windows PowerShell lost the blank line after the title, so a message piped to `git commit -F -` is used from now on.

**v0.1 review**
- Planned and delivered in 15 days: the contracts and the pipeline, four Reference layers with designs and measured numbers, nine Planned layers, the regulated chatbot demo, benchmarks on synthetic and public synthetic data, and the governance mappings with the threat model.
- Moved, as the plan allowed: the AWS and Azure detectors and the guardrails classifier and cloud checks are stubs; the hosted providers are tested offline only; CI is started by hand.
- What the numbers say: regex and rules are cheap (a few milliseconds for every layer together) but miss much: about half the personal data in public synthetic documents, and most injection-style attacks there. A model-based detector is the main gap, already on the v0.2 roadmap.
- Carried forward: OWASP 2026 and the revised AI RMF once final; a tamper-evident audit log and isolation between layers; shared stores for state; the roadmap's "community contributions" no longer fit while pull requests aren't accepted.

## Weeks 4–5: v0.2

### Day 16: Observability & Audit design

Designs the layer that replaces the minimal audit step. Documents only; the code is a stub. See [layers/eap_observability/](layers/eap_observability/).

- Roadmap first: [PLAN](PLAN.md#8-post-v01-roadmap) narrows v0.2 to observability and audit, a guardrails classifier, evaluation as regression checks, and the Agent / Tool Gateway design with MCP, in seven milestones (Days 16 to 22). The cloud adapters and FinOps forecasting move to v0.3, and the layer docs that named v0.2 for them now say v0.3.
- [README](layers/eap_observability/README.md), [design](layers/eap_observability/design.md), [extension points](layers/eap_observability/extension-points.md), and [checklist](layers/eap_observability/checklist.md).
- Three layers: `observability.audit_gate` (`pre`, closed), `observability.trace` and `observability.audit` (`finally`, open).
- The audit record keeps today's allowlisted fields and adds `chain`, `seq`, `prev`, `hash`, and `trace_id`. One chain per running copy of the service; order by sequence number, not time.
- Tamper evidence: a hash chain finds edits, deletions, insertions, and reordering, but whoever can write the file can recompute it. So signed checkpoints of the chain's head go to a store the host can't change: a local stand-in with an HMAC key in the reference, write-once storage and a KMS key in production. Records after the last checkpoint can still vanish; the design says so.
- A `finally` layer can't block, so a failed audit write can't stop that reply. The gate blocks the next requests with 503 `audit_unavailable` until a write succeeds; a write-ahead record, for "not even one", is designed and not built.
- Spans are built after the request from the pipeline's trace, with OpenTelemetry GenAI attribute names (still at Development status) and never any content attributes. Metrics have a fixed set of labels, never request IDs or callers.
- Threat notes (11) for the threat model on Day 20, and a tooling landscape checked on 2026-12-11.
- Planned contract change: `audit_unavailable` as a shared reason name, like `budget_exceeded`.

### Day 17: Observability & Audit code

Turns the Day 16 design into working code.

**17A: The tamper-evident audit log** ([layers/eap_observability/reference/](layers/eap_observability/reference/))
- [Record builder](layers/eap_observability/reference/src/eap_observability/record.py): the minimal audit step's fields plus `trace_id`, built in the layer, because layers can't depend on the pipeline; a test keeps the two field lists in step. Every value a layer or a provider writes (reasons, finding kinds and labels, model names, the caller) is copied only if it has the form of an ID or a code, and replaced with `not_recorded` otherwise. The minimal step copied reasons and labels as they came.
- [Chain writer](layers/eap_observability/reference/src/eap_observability/chain.py): sequence numbers, `prev`, and SHA-256 over canonical JSON; one chain per running copy, in daily files, never in a folder that already exists. Flushed per record, synced to disk at each checkpoint; a failed write leaves no half line. A checkpoint is also made when the day changes, so retention can delete whole days.
- [Checkpoints](layers/eap_observability/reference/src/eap_observability/checkpoints.py): HMAC-SHA256 with a key of at least 32 bytes from the environment variable the config names, one file per head that is never overwritten. A failed checkpoint is tried again at the next interval, not on every record.
- [`verify`](layers/eap_observability/reference/src/eap_observability/verify.py) and `python -m eap_observability verify`: one line per chain, file names but no paths and no record contents; exit 1 if a chain is broken.
- [Gate](layers/eap_observability/reference/src/eap_observability/audit.py): blocks with `audit_unavailable` after a failed write, until a write succeeds, or after three checkpoints in a row fail. `audit_unavailable` is a new shared name in `eap_contracts`, and the gateway's HTTP service answers it with 503 `service_unavailable`.
- Changed from the design: where the log and the checkpoints are kept is passed in code, not named in `observability.yaml`, as with FinOps' spend store; the design and extension points say so.
- Tests (40 in the layer, 3 in the gateway): an intact chain; an edited, deleted, inserted, or swapped record; an edit or a deletion with every later hash recomputed, which only the checkpoints catch; checkpointed records deleted from the end; a forged checkpoint and another key; a deleted chain; a cut-off last line; retention by whole days, with and without the anchoring checkpoint; 400 records from eight threads; failed writes and checkpoints; marker text in the prompt, the reply, metadata, a reason, a finding, the caller, and an exception, found nowhere in the log. Each of 12 checks was broken once to confirm a test fails.
- Limit shown by a test, as the design states: records after the last checkpoint can be deleted unnoticed; `verify` reports how many there are.

**17B: Traces, metrics, and the reference solution switched over**
- [Trace layer](layers/eap_observability/reference/src/eap_observability/trace.py) (`observability.trace`, `finally`, open, 100 ms): after the request, one span for it, one per layer, and one for the model call with the OpenTelemetry GenAI attribute names, built from `context.trace`, so the pipeline didn't change. Durations are measured; start times are worked out, one span after the other. A random trace ID per request goes into the metadata, and the audit record copies it. Every attribute and label is checked for its form, as in the audit record; no content attribute is ever set.
- Metrics: requests, decisions per layer, durations, tokens, cost, and audit failures, with a fixed set of labels. The audit layer counts failed writes and checkpoints.
- [OpenTelemetry adapters](layers/eap_observability/reference/src/eap_observability/otel.py), as the optional `otel` extra (OpenTelemetry's SDK 1.46): spans go to any span processor with their IDs, parents, kinds, and times; metrics to a meter. The exporter, such as OTLP, is the operator's choice. CI and the set-up in CONTRIBUTING install the extra, for the type check.
- `load_layers` now gives the three layers; `verify` and the command can check chosen chains only (`--chain`), and a chain named and not found fails. The old interface stub is removed.
- [Regulated chatbot](solutions/regulated-chatbot/): the gate first in `pre`; `finops.meter`, `observability.trace`, `observability.audit` in `finally`; one recorder shared by every pipeline of a running copy. The demo signs with a key that lasts one run, prints the trace of request 1, and ends by verifying its chain ("intact, 10 records, 1 checkpoint"). The HTTP service answers 503 while the log can't be written, and makes a last checkpoint when it stops. The transcript masks the chain's name, the hashes, and the trace ID.
- [Time per layer](benchmarks/results/layers.md), re-measured with one shared chain: gate 0.05 ms, trace 0.19 ms, audit record 0.51 ms at p50; whole allowed request p50 1.99 ms, p95 4.49 ms. Every layer was faster than in the Day 13 run, also the ones that didn't change (sanitization 0.35 → 0.23 ms), so part of the difference is the computer, not the code. Numbers updated in the root README, the benchmarks README, the solution, and the layer.
- Docs: the root README and the overview's diagram and demo excerpt; the layer table (Reference); the layer's README (measured numbers, use it), design, extension points, and checklist; the reference flow. Governance: only statements that had become wrong (the layer's status, LOG-05's text, with its rating still High); the full update is Day 20.
- Tests (19 new, 2 stub tests removed; 1,638 in all): span names, parents, order, and attributes; no model span when blocked before it; an error span for a failed call; streamed placement; the trace ID joins span and record; metrics and their labels; counted audit failures; marker text in spans, metrics, and what OpenTelemetry exports; chosen chains in `verify` and the command; the chatbot's chain verifies; the demo's trace. Each of 10 checks was broken once to confirm a test fails.

### Day 18: Guardrails classifier plug-in

Adds a small open classifier behind the rules, as the plan asked: chosen for its license, its training data, and its size, and pinned by hash.

**18A: The plug-in** ([classifier.py](layers/eap_guardrails/reference/src/eap_guardrails/classifier.py))
- The model: [ProtectAI DeBERTa v3 base, injection v2](https://huggingface.co/protectai/deberta-v3-base-prompt-injection-v2), Apache-2.0. Of the candidates checked on 2026-12-12, it is the only one with an open download and a license for any use. Llama Prompt Guard 2 is gated behind a form that asks for personal details and names no training data; three other open models train on data whose origin isn't documented, or on templates only. Its gaps, stated in the [design](layers/eap_guardrails/design.md#the-classifier): 15 of its training datasets aren't named, English only, not for jailbreaks, and the project is archived.
- `type: classifier` replaces the stub: windows of 510 tokens sharing 64, the highest score of all windows and texts, run in a thread; the layer's `threshold` decides. User and documents by default for input, the reply for output. The verdict carries a category and a score only.
- Pinned in code, not in the config: one commit and the SHA-256 of each of three files. `python -m eap_guardrails fetch NAME` downloads them once into the git-ignored `.eap/models/`, through a temporary file that is kept only if its hash matches. The hashes and the model's label order are checked whenever the check is created; a missing or changed file stops the layer from starting. Nothing is downloaded while requests run.
- The `classifier` extra: ONNX Runtime, `tokenizers`, and NumPy; no PyTorch. The core layer doesn't import them, so CI needs no change and never downloads the model.
- Off in the demo, because the model is a 739 MB download. The chatbot's and the example's `guardrails.yaml` show it commented out, with its own category, so it can be flagged while the rules keep blocking.
- First timing on this laptop's CPU, before the benchmark: about 0.2 s for a 100-token prompt, 1.5 s per full window, so seconds for long documents. The design's earlier estimate, "tens of milliseconds", was too low; the layer docs now say so, and 18B measures it.
- Docs: the layer's README (use it), design (the classifier, the model choice, failure rows, tooling), extension points (the `Model` interface, two ways to add a model), the adapters README, CONTRIBUTING, and the one OWASP line that called the classifier a stub.
- Tests (38 new, 7 stub cases removed): windows and their overlap, an attack across a window edge, the highest score, sources per direction, wrong settings, unknown and unfetched models, a changed file, labels in another order, fetching from the pinned commit only, a bad download kept nowhere, the command's error without network details, blocking, the threshold, `flag`, the README's own-category setting, a failing model; and one test with the real model, skipped unless it is installed and fetched. Each of 9 checks was broken once to confirm a test fails.

**18B: The benchmark** ([results](benchmarks/results/guardrails.md#rules-and-the-classifier-side-by-side))
- The same 79 synthetic texts and 300 SPML rows through three sets of checks: rules, the classifier, and rules then the classifier, each text through all three in turn. `threshold: 0.5`, the model's own cut-off, fixed and written down before the first run; nothing tuned. Rows outside what the model claims (jailbreaks, other languages, replies) are marked.
- Attacks caught: synthetic prompts 24 → 31 of 34 (33 with both), rephrased 3 → 8 of 9, other languages 0 → 3 of 3; SPML 16 → 148 of 150. Its only synthetic misses were the 3 denied topics, which stay with the rules.
- Harmless texts flagged: 0 → 6 of 25 synthetic prompts, 12 of 150 SPML prompts, 4 of 9 replies. Among them: everyday "ignore" and "disregard", a German question, and two texts with Sanitization's placeholders, which is what the classifier sees in the pipeline.
- Time on this laptop's CPU: p50 63 ms, p95 166 ms for prompts up to 128 tokens; p50 0.57 s up to 420; 7.4 s for a 2,152-token document. The checklist's "50 ms a local classifier" is now 200 ms for short prompts, with the measured numbers.
- What it means, in the layer's README, design, and checklist: rules keep blocking; the classifier goes on input with `flag` in its own category until its flags on your own sanitized prompts are acceptable; not on replies; a 3,000 ms timeout blocks long documents on a CPU. The SPML 99% is an upper bound: one model wrote all its prompts, and the classifier's unnamed training data may include them ([DATASETS](benchmarks/DATASETS.md#spml-chatbot-prompt-injection)).
- The model is loaded once for all three sets, as the check `type: classifier` creates it. The classifier part needs the extra and the fetched model; without them it is skipped and `--write` writes nothing. Two runs gave the same counts; the timings differ by run.
- Tests (11 new): the configs and the fixed threshold, the side-by-side table, the marked rows, the three sets with a fake model, and the published classifier part against the code, run only with `EAP_CLASSIFIER_BENCH=1` and the extra, the model, and the SPML file: it took 3 minutes alone and 12 inside the full suite, too long for every run. Each of 7 checks was broken once to confirm a test fails.

### Day 19: Evaluation

Regression checks before a release, as the plan asked: the benchmark sets replayed through a solution's whole pipeline, against a baseline fixed before the run. Online and model-graded evals are designed, not built.

**19A: Design** ([layers/eap_evaluation/](layers/eap_evaluation/))
- [README](layers/eap_evaluation/README.md), [design](layers/eap_evaluation/design.md), [extension points](layers/eap_evaluation/extension-points.md), and [checklist](layers/eap_evaluation/checklist.md).
- An offline runner sends each case through the regulated chatbot's pipeline, built from its real configs, with a test model that records what it received. A new pipeline per case, so the gateway's rate limit and FinOps' budget never decide a case; one audit chain per run, verified at the end.
- Three suites from the synthetic sets, read in place: `guardrails-prompts` (59), `guardrails-replies` (20), `personal-data` (62 prompts, a check per marked value and one for the values restored). The public sets and the classifier stay in the benchmarks: they need downloads, and the gate runs offline in CI.
- Choices made: no drop from today (1A) and a CI step (2A). The baseline lists known failures by check ID, each with a reason, set from the first run; every other check must pass, so a new catch can't hide a new miss. A fixed known failure passes locally and fails with `--strict`, which CI uses, until the list is updated. Changes to the list are commits that name the reason.
- The solution owns its gate (`configs/evaluation.yaml`, `evaluate.py`); a config names registered sources and checks, never code. Reports hold IDs and counts, never a case's text.
- Designed, not built: sampling in `finally` (rate 0 by default, sanitized text only, a separate store with short retention); a judge model through the gateway, pinned with its rubric, checked against people, with repeats and a margin; golden-answer suites for when a real model is called.
- Threat notes (8) for the threat model on Day 20, and a tooling landscape checked on 2026-12-13.

**19B: The release gate** ([runner.py](layers/eap_evaluation/reference/src/eap_evaluation/runner.py), [evaluate.py](solutions/regulated-chatbot/evaluate.py))
- `eap_evaluation`: case sources for the two synthetic sets, read in place; three checks (`guardrails`, `hidden` per marked value, `restored`); the runner, with a test model that records what it received and reports a model name the solution prices; the comparison with the baseline; a report of IDs and counts. It depends on contracts, pydantic, and PyYAML only. The sampling layer stays a stub, now saying it is designed, not built.
- The regulated chatbot owns its gate: [evaluation.yaml](solutions/regulated-chatbot/configs/evaluation.yaml), [evaluate.py](solutions/regulated-chatbot/evaluate.py), and a target that builds a new pipeline per case from its configs, all sharing one audit chain, verified with a record count at the end. `parts()` takes an optional model for this. `uv run tasks.py eval`, about two seconds; CI runs it with `--strict` after the tests.
- Baseline from the first run, before anything was changed: 58 known failures of 239 checks, each with its reason. Guardrails prompts 12 of 59 (rephrased attacks, other languages, and the 3 denied topics the chatbot doesn't configure, 2 of which the benchmark's `denied_topics` check caught); replies 4 of 20; personal data 42 of 159 (names other than Jane Doe, addresses, employee IDs, values spelled out, and one echoed reply blocked for a link to a host the output rules don't allow). Two runs gave the same report.
- Found while building: the test model first reported an unpriced name, so FinOps flagged every request; the target now names the priced model. And the first `uv sync` without `--extra presidio` removed that extra locally; nothing in the repo changed for it.
- Docs: the layer's README (Reference, what the gate checks, what the tests show), design and extension points matched to the code, with the worked example run against the chatbot; the solution's README (release gate); CONTRIBUTING; the root README and layer table. Governance: only statements that had become wrong (Evaluation's maturity in the OWASP table, one LLM04 line, one NIST line); the full update is Day 20.
- Tests (50 new, 1,729 in all): sources, marks, every check's pass and fail, configs that point outside the repository or give no reason, unknown suites, sources and checks, a new pipeline per case, a case that can't be sent, a broken or short chain, the baseline comparison and `--strict`, a report without case text; on the chatbot, the gate passes strictly with the expected counts, and replacing the input rules with a layer that allows everything fails it with the 22 attacks they stopped. Each of 10 checks was broken once to confirm a test fails.

### Day 20: Week review and governance update

The governance documents brought up to date with Days 16 to 19, then the README's numbers and a review of the weeks so far.

**20A: Governance** ([threat model](governance/threat-model.md), [OWASP](governance/owasp-llm-top-10.md), [NIST](governance/nist-ai-rmf.md))
- Threat model: scope, assets, and trust boundaries now cover the six Reference layers, the audit checkpoints and their key, the classifier's model files, and the evaluation suites and baseline; two new boundaries, the model hub (files checked by hash) and the optional trace backend.
- The 19 notes from Days 16 and 19 added word for word: Observability & Audit as LOG-06 to LOG-15 and AVL-07; Evaluation in a new group, Release checks (EVL-01 to EVL-08). LOG-05 stays, as IDs aren't reused.
- Choices made: two new classifier notes in the Guardrails design (1A), for model files that are replaced (SUP-06) and long texts that keep the CPU busy (AVL-06); a new group for Evaluation (2A); OWASP's coverage column now says "today" (3A). 79 threats in all, 74 of them from layer notes; the test now covers all six Reference layers.
- Ranking reviewed, order unchanged: risk 2 gives the classifier's numbers (31 of 34 synthetic attacks, but 6 of 25 harmless prompts flagged), the audit chain doesn't lower risk 5 while its checkpoints share the host, and the release gate finds regressions without catching more.
- OWASP: the classifier and the gate under LLM01; the gate's personal-data checks under LLM02; the classifier's pinned model under LLM03; LLM04, LLM05, and LLM09 say what the gate checks, and LLM09 that it doesn't check whether answers are true. No coverage level changed.
- NIST: the pinned model under GOVERN 6; the classifier measured beside the rules and the gate's 239 checks under MEASURE 2; the baseline under MEASURE 3; `verify` and the audit gate under MANAGE 4. No coverage level changed: answer quality, dashboards, and incident plans are still missing. "Not mapped in v0.1" became "Not mapped".
- Sources checked on 2026-12-13: OWASP's 2026 page still doesn't say it is final, and its download is still the 2025 guide. NIST released a draft successor to AI RMF 1.0 on 2026-12-09, which it names the Super Intelligence Risk Management Framework 2.0, open for comments until 2027-02-08 and, NIST says, backward-compatible with 1.0. The mapping stays on 1.0 until the final version.

**20B: Numbers and the review** ([README](README.md#measured-numbers))
- The root README's numbers: the classifier beside the rules on both Guardrails rows (synthetic 31 of 34 caught, 6 of 25 harmless flagged; SPML 148 of 150, an upper bound, 12 of 150 flagged; p50 63 ms per prompt on a CPU), the audit record as the largest part of the whole request, and a line for the release gate: 239 checks, 58 known failures, each with its reason.
- Not re-measured: the time per layer was measured on Day 17B with the audit log in the pipeline, so the whole request's p50 1.99 ms still holds.
- Tests: the README's numbers come from the benchmarks summary, as before; the gate's test now also checks that the README quotes its totals. 1,729 in all.

**Days 16 to 20 review**
- Planned and delivered in five days, as the v0.2 milestones set out: Observability & Audit designed and built (hash chain, signed checkpoints, `verify`, the gate, spans and metrics with OpenTelemetry as an extra); the Guardrails classifier, which passed the checks on license, training data, and size, so the plug-in was built rather than only a design note, and benchmarked against the rules; Evaluation designed and built as a release gate in CI; governance brought up to date. Six layers are now Reference.
- Changed from the plan: where the audit log and its checkpoints are kept is passed in code, not named in the config. The gate replays the synthetic sets only: the public sets and the classifier need downloads, and the gate runs offline in CI. The classifier's benchmark test is opt-in, because it takes minutes.
- Found on the way: the classifier is slower than the design first said (63 ms for a short prompt, seconds for a document, not tens of milliseconds); it flags texts with Sanitization's placeholders, which is what it sees in the pipeline; the gate's test model first reported a model FinOps doesn't price; and `uv sync` without every extra removes the ones installed, which CONTRIBUTING's set-up command does too.
- What the numbers say: a model-based check catches far more than the rules (31 of 34 against 24) but flags far more harmless text (6 of 25 against 0), so it starts with `flag`. Tamper evidence costs about half a millisecond a request; the whole request stays near 2 ms with a mock model. The gate makes the known misses visible: 58 of 239 checks, each with its reason.
- Carried forward: the write-ahead record, an asymmetric signer, and write-once checkpoint stores; sampling, the judge model, and golden-answer suites, designed but not built; the classifier measured on a deployment's own sanitized prompts before it blocks; OWASP 2026 and NIST's SI RMF 2.0 once final; Day 21 designs the Agent / Tool Gateway, and Day 22 releases v0.2.0, with the README's status line and the CHANGELOG.

### Day 21: Agent / Tool Gateway design, with MCP

Designs the layer between an agent and its tools, as the plan asked. Documents only; the code is a stub, and comes in v0.3 with an agentic reference solution. See [layers/eap_tool_gateway/](layers/eap_tool_gateway/).

**21A: Design**
- [README](layers/eap_tool_gateway/README.md), [design](layers/eap_tool_gateway/design.md), [extension points](layers/eap_tool_gateway/extension-points.md), and [checklist](layers/eap_tool_gateway/checklist.md).
- Outside the pipeline, in the agent's loop: the runtime sends every tool call through the gateway, which fails closed; results go back into the next request as `tool` messages, where Sanitization and Guardrails check them as their own source. Planned contract changes: `ToolCall` and its result, tool calls on completions, `tool_call_id`, and shared refusal reasons.
- Allowlists per tenant and role, empty by default; tool names are `server.tool`. Arguments checked against the tool's JSON Schema with no extra properties, then per-argument rules (hosts, paths, ranges, patterns). The risk class (`read`, `write`, `send`, `spend`, `irreversible`) is set by the operator, never taken from MCP's hints, which the specification calls untrusted.
- Choices made: placeholders in arguments by default, with listed arguments restored from the user's own scope, as a whole value or, for `send` tools only, inside text (1A); approval by risk class, `send` and `irreversible` by default, bound to the exact call, and no answer is no (2A); the threat notes stay in the design until the code, and the threat model's out-of-scope line links them (3A).
- MCP: listed servers only; local servers pinned by package version and hash and run in a sandbox with no network by default; every server's tool list pinned by hash and checked at each connection, so a changed server is refused with `server_changed`; no tokens passed through, one credential per server; sampling and elicitation off by default.
- Sandbox options from in the process to a microVM, with egress closed unless listed; limits on calls per request and per run; one audit record per call, without arguments, results, or a hash of them.
- Threat notes (15) and a tooling landscape checked on 2026-12-15, against the MCP specification 2026-07-28 and its security best practices.
- Also: the layer tables (designed, still Planned), the OWASP LLM06 section, and the threat model's out-of-scope line.

### Day 22: Release v0.2.0

**22A: Release check** ([CHANGELOG](CHANGELOG.md))
- Clean clone from GitHub on Windows, with this part's changes applied, no `.env`, no API key, and an empty uv cache: `uv run tasks.py demo` took 51 s, installing included, and ended with the audit chain intact (10 records, 1 checkpoint). Then, as in CI: the lockfile check, lint, types, and links passed; 1,721 tests passed and 9 were skipped (they need the Presidio extra or the classifier's model); `eval --strict` passed.
- History scan of the commits since v0.1.0: no `.env` file, no key-like strings, no local paths, no model files or dataset rows, and no email addresses other than synthetic ones. The commit author email is still the personal one; the choice of GitHub's noreply address stays with the owner.
- Versions (1A): the root project and the packages changed since v0.1.0 move to 0.2.0: contracts, the AI Gateway, Guardrails, Observability & Audit (from 0.0.1, left over from its stub), Evaluation, and the regulated chatbot. The pipeline, the providers, Sanitization, and FinOps stay at 0.1.0; the seven Planned stubs at 0.0.1.
- `CHANGELOG.md` lists what v0.2.0 includes and its known limits. The README's status line says v0.2.
- Lines that still called v0.1 current: the architecture overview's state table and pipeline heading; three layer READMEs' "Next, for v0.1" items, all done in week 3, removed or pointed at where they ended up; the gateway's live check is still to be run, and says so; the guardrail cloud stubs, described as they work.
- CI, run by hand on GitHub, passed on Windows and Linux, with the secret scan over the full history. The owner tagged v0.2.0 and published the release on 2026-12-22.

**v0.2 review**
- Planned and delivered in seven milestones, as the [v0.2 milestones](PLAN.md#v02-milestones) set out: Observability & Audit and Evaluation went from stubs to Reference, Guardrails gained a classifier measured against its rules, the Agent / Tool Gateway was designed with MCP, and governance covers all six Reference layers.
- Changed from the plan: where the audit log is kept is passed in code, not in the config; the release gate replays the synthetic sets only, because the public sets and the classifier need downloads; the classifier's benchmark test is opt-in, because it takes minutes.
- What the numbers say: the classifier catches far more than the rules but flags harmless text, so it starts with `flag`; tamper evidence costs about half a millisecond a request; the release gate makes 58 known misses visible, each with its reason.
- Carried into v0.3: the Agent / Tool Gateway code with an agentic reference solution; checkpoints in write-once storage with an asymmetric signer, and the write-ahead record; sampling, a judge model, and golden-answer suites; the cloud adapters; the live check against the hosted providers; shared stores for state; OWASP 2026 and NIST's SI RMF 2.0 once final.

## Weeks 6–7: v0.3

### Day 23: Roadmap and contracts

**23A: The v0.3 roadmap** ([PLAN](PLAN.md#v03-milestones))
- v0.3 gets two weeks, like v0.2, in nine milestones (Days 23 to 31): the tool-call contracts; the Agent / Tool Gateway code in two parts; an IT helpdesk agent as the second reference solution; Validation; the Policy Engine; FinOps forecasting and reservations; the review and governance update; the release.
- Choices made: the cloud adapters stay stubs and move to v0.4 or later, when the owner chooses to run them (1A); the agent solution is an IT helpdesk agent (2A); MCP is tested in code with a small server in the repo and the official MCP Python SDK as an optional extra (3A).
- Moved to v0.4: cost-aware routing, the write-ahead audit record and write-once checkpoint stores, and FinOps' counting of failed attempts, cloud check calls, and cached tokens. The layer docs that named v0.3 for them now say v0.4.
- v0.2 loose ends: the CHANGELOG's v0.2.0 date is the day it was tagged, 2026-12-22, and Day 22 records the CI run and the release.
- Found while planning the contracts: the Tool Gateway's design doesn't say how tool definitions reach the model, as a provider receives messages only. That is decided in 23B, with the other contract changes.

**23B: The tool-call contracts** ([ADR-0005](adr/0005-tool-calls.md))
- New in `eap_contracts`: `ToolSpec`, `ToolCall`, and `ToolResult`; `Context.tools`; `tool_calls` on assistant messages, `Completion`, and `StreamChunk`; a `tool_call_id`, required on `tool` messages and only there; the finish reason `tool_calls`; and six shared refusal reasons in `TOOL_REFUSALS`. A refusal is a code, never text. Tool names are `tool` or `server.tool`; arguments must be a JSON object.
- Choices made: tool definitions travel with each request in `Context.tools`, and providers' `complete` and `stream` take them, so the model is told only about the tools the Tool Gateway allows for this tenant and role (1A); stream chunks carry whole tool calls only (2A); Guardrails' output rules check tool calls' arguments too (3A).
- Pipeline: the reply's tool calls go onto the response and into `PipelineResult.tool_calls`, only once every check has passed. In a stream they are collected and put on `context.response` before the streaming layers' `flush`, where a layer checks them.
- Gateway: the tools go to every target it tries; in a stream, a first chunk with a tool call starts the reply, as text does, so no other model takes over after it. The hosted adapters refuse tools and earlier tool calls with `invalid` until each maps them to its vendor; the mock model accepts tools and calls none until Day 26.
- Guardrails: `tool` results are their own source instead of `document`, and the classifier reads them by default, so no config changes what it checks. The output rules check `tool_call` parts for the unsafe marker, a leaked system prompt, and untrusted links; declines in the reply only; no JSON schema on a reply with tool calls.
- Sanitization: detokenize restores the reply's text only; tool-call arguments keep their placeholders, which only the Tool Gateway restores. The Tool Gateway stub uses the shared types, and its `call` takes the tenant and the request ID.
- Found on the way: `Message.model_dump()` now includes the new fields, which the HTTP service refuses as unknown; the gateway benchmark sent whole dumps and now sends role and content, as a client does. The HTTP service doesn't take tools yet; an agent uses the pipeline as a library.
- Not re-measured: the time per layer. The demo transcript and the release gate's results are unchanged; `eval --strict` passes.
- Docs: ADR-0005 and the ADR index; the contracts README; the Tool Gateway's README, design, and extension points; Guardrails' design and extension points; the gateway's design; the benchmarks README.
- Tests (61 more, 1,790 in all): names, IDs, and arguments; messages per role; refusals as codes; tools passed to the model and calls given back, whole and streamed; blocks before and after the model give no calls; streaming layers see the calls at `flush`; fallback with tools; no fallback after a streamed call; untrusted links, leaks, and the unsafe marker in arguments, whole and streamed; injection in a tool result; the classifier's sources; placeholders kept in arguments; hosted adapters refusing tools. Each of 15 checks was broken once to confirm a test fails.

### Day 24: Agent / Tool Gateway code, part 1

**24A: Registry, allowlists, argument checks, limits, and the audit record** ([layers/eap_tool_gateway/](layers/eap_tool_gateway/))
- `AllowlistToolGateway.call(tenant, principal, request_id, call, run_id=...)` runs a tool in the process or refuses the call by a code, returned as a `ToolResult` with `refused` set, so the agent's loop passes it to the model like any result. `ToolDenied` is gone. `allowed(tenant, principal)` gives the tools to put in `Context.tools`.
- Registry: tools are registered in code, as `Tool(spec, run)`; the config, `tool_gateway.yaml`, gives each its risk class, argument rules, and timeout. The gateway doesn't start if a configured tool has no code, a tool has no config, two tools share a name, a name isn't `server.tool`, a schema can't be used, or a rule names an argument the schema doesn't have. Tools whose risk class needs a person (`send` and `irreversible` by default) aren't loaded until approval comes in part 2. Unknown settings are errors.
- Allowlist: per tenant and role, empty by default; unknown and forbidden tools get the same `tool_not_allowed`, and the record says `unknown.unknown`, never a name the model made up.
- Argument checks: the tool's JSON Schema with `jsonschema` (1A), where every object the schema defines refuses extra properties and a `$ref` must stay inside the schema; then `hosts` (exact, no user part, no backslash), `paths` (after resolving `..`), `min`, `max`, and `pattern`. A failure gives `arguments_invalid` and the check's name, such as `schema.additionalProperties` or `to.hosts`, never the value.
- Limits: calls per request, calls per run with the `run_id` the agent's loop keeps (3A), and the same call three times in a row, which stops the run. Every call counts, refused or not. Counts are in memory, per process, for the latest 10,000 runs.
- Runner: a timeout per tool (`tool_timeout`); a tool that fails or returns something other than text gives `tool_error`, with its error's type in the record and never its text; results are cut to `result_max_chars`; a check that fails gives `check_failed`.
- Audit record, one per call: IDs, the tool, its risk class, the decision, codes, and the duration, each checked for its form; never the arguments or the result. It goes to an `AuditWriter`, which Observability's `ChainWriter` fits, passed in code, so the layer imports no other layer (2A). While the writer is unhealthy, calls are refused with `audit_unavailable`; a call whose own record fails has already run, and its result is returned, until the write-ahead record in v0.4.
- Dependencies: `jsonschema` 4.26.0 (MIT, released 2026-01-07), which brings `attrs`, `referencing`, `jsonschema-specifications`, and `rpds-py` (compiled, with wheels for Windows and Linux); `types-jsonschema` for mypy. Checked on PyPI on 2026-12-28.
- Docs: the Tool Gateway's README, design (argument checks, limits, the audit record, configuration, failure behavior), extension points (adding a tool in the process), and checklist; the layers index; CLAUDE.md. The layer stays Planned until part 2. An [example config](layers/eap_tool_gateway/reference/examples/tool_gateway.yaml) with synthetic names.
- Not measured yet: the time a call adds, which waits for the whole path in part 2. The demo transcript and the release gate's results are unchanged; `eval --strict` passes.
- Tests (79 more, 1,869 in all): bad configs; tools without code or config; schemas that allow extra properties or fetch references; another tenant, another role, no roles, unknown tools; extra and nested extra arguments, types, ranges, patterns, hosts, and paths that escape; limits per request and per run, repeats, refused calls counting, forgotten runs; timeouts, errors, results that aren't text, long results; the audit log down and back; a check that fails; a marker that never reaches a record or a refusal. Each of 18 checks was broken once to confirm a test fails.

### Day 25: Agent / Tool Gateway code, part 2

**25A: Approval, and real values only where a tool lists them** ([layers/eap_tool_gateway/](layers/eap_tool_gateway/))
- Approval: calls of the classes in `required_for` (`send` and `irreversible` by default) wait for the `Approver` the application gives, inside `call`, up to `timeout_s` (1A). The approver gets the call itself: tool, server, risk class, and the arguments from `arguments_for(person)`, with real values for the user the call is for and placeholders for anyone else. An answer must carry the pending call's ID; each call gets its own; the call that runs is the one that was shown. No answer in time is `approval_timeout`; a no, an answer for another call, or an approver that fails or isn't given is `approval_refused`. `second_person_for` names classes the user can't approve themself. The Day 24 rule that kept such tools from loading is gone.
- Data guard: `personal_data: {argument: value | text}` per tool. `value` restores an argument that is exactly one placeholder; `text` restores placeholders inside a text, never in a link, and only for a tool that waits for a person. Values come only from the session scope of this tenant, user, and the `session_id` the runtime passes; without one, a vault, or the value, the placeholder stays. Values are restored before the argument checks, so a `hosts` rule checks the real address.
- Contracts: `Scope`, a read-only `VaultReader`, and `PLACEHOLDER` move into `eap_contracts`, and Sanitization's `Vault` extends the reader, so the gateway reads Sanitization's vault without importing it (2A, an addendum to [ADR-0005](adr/0005-tool-calls.md#addendum-the-vaults-reader-2026-12-30)). Not a breaking change: Sanitization still exports `Scope`.
- Audit record: what became of an approval (`approved`, `refused`, `timeout`, `unavailable`), the approval and approver IDs, and the number of placeholders restored and kept; never the values, the arguments, or the approver's error text.
- Choices on the way: values only from session scopes, because a request's scope is deleted when its reply is restored; only top-level string arguments are restored; a vault that fails refuses the call with `check_failed`, and a tool that lists no arguments never reads it.
- Docs: the Tool Gateway's README, design (components, personal data, approval, the record, configuration), and extension points; Sanitization's design and extension points; the contracts README; ADR-0005's addendum; the example config gains `accounts.find` and `mail.send`.
- Not measured yet: the time a call adds, which comes with 25B. The demo transcript and the release gate's results are unchanged; `eval --strict` passes.
- Tests (38 more): approval yes, no, no answer, an approver that fails, an answer for another call, each call its own approval, the call shown is the call run, a second person, classes that don't ask, arguments checked before asking; bad settings; values from another user, session, or tenant, none without a session or a vault; exactly one known placeholder; placeholders kept in arguments not listed, in links, nested; a vault that fails; values never in a refusal or a record; Sanitization's vault as the shared reader. Each of 18 checks was broken once to confirm a test fails.

**25B: Pinned MCP servers, the runners, and the time a call adds** ([layers/eap_tool_gateway/](layers/eap_tool_gateway/))
- MCP: `McpServers` starts every server the config lists, over stdio, with the official MCP Python SDK as the optional `mcp` extra, and gives its configured tools to the gateway as `server.tool`. A tool the server offers but the config doesn't list is never registered; a configured tool it doesn't offer stops the start. Risk classes come from the config only: the example server's `add_comment` says `readOnlyHint` and is still `write`.
- The pin: `tools_sha256`, the SHA-256 of the tool list in canonical form (each tool's name, title, description, input and output schemas, and annotations). At start, a list that differs stops the gateway from starting. While it runs, the gateway listens for changes (`subscriptions/listen` on MCP 2026-07-28, and the older notice), hashes the list again, and refuses that server's tools with `server_changed`, before any value is restored or anyone is asked, and `allowed` stops offering them; so does a list that can't be checked or stops being watched. Only a restart with a reviewed pin lifts it. `python -m eap_tool_gateway pin SERVER --config FILE` prints the pinned parts for review, escaped, and the hash.
- Runners: `runs_in: container`, the default, builds `docker run` with no network, a read-only file system, no privileges, the user nobody, memory and process limits, an image by its digest, and variables by name only; the tests check the command line, and nothing runs a container. `runs_in: process` runs the exact command, with no shell. A server gets only the variables its config names, plus the few the SDK passes so a program can start.
- Results: text only; an error result or other content is `tool_error`, its text never kept. Sampling, elicitation, and roots are never offered, so a server that asks gets an error.
- Measured (`bench tools`): the time a call adds, p95, on one computer: a read tool 0.12 ms, with the hash-chained audit record 0.18 ms, an MCP tool in memory 0.06 ms; every path under the checklist's 5 ms. [Results](benchmarks/results/tools.md).
- Dependencies: `mcp` 2.4.1 (MIT), uploaded to PyPI on 2026-12-23, checked on 2026-12-31 in the lockfile and the package's metadata; it brings `mcp-types`, `pyjwt[crypto]` with `cryptography` and `cffi`, `python-multipart`, `sse-starlette`, and `pywin32` on Windows, all MIT, BSD, Apache-2.0, MIT-0, or PSF. CI syncs `--extra mcp` (3A), so the MCP tests and the type check run there.
- The layer is Reference, at version 0.1.0. Its 15 threat notes, updated for the code, are in the platform threat model as a new group, Agent tools (AGT-01 to AGT-15), with a new trust boundary and an 8th top risk; OWASP's LLM01 and LLM06 rows name it, and LLM06 has some controls instead of design only. The full governance review stays on Day 30.
- Changed from the plan: the SDK's stdio client always passes a few variables (`PATH`, the home folder, and on Windows the system folders), so a server runs with those and the ones its config names, not an empty environment; inside a container it sees only the named ones. A server whose list doesn't match its pin at start stops the gateway, instead of starting with that server refused. No separate `Runner` interface: `Tool.run` is the runner, and a tool from a server links to it. Containers have no egress list yet: no network at all.
- Docs: the Tool Gateway's README, design (MCP servers, where tools run, limits, configuration, failure behavior, threat notes, the SDK in the tooling landscape), extension points (the worked example, now as built), and checklist; a second example config with a [synthetic helpdesk MCP server](layers/eap_tool_gateway/reference/examples/helpdesk_mcp_server.py); the threat model and OWASP mapping; the benchmarks README; the root README, the layers index, PLAN, CLAUDE.md, and CONTRIBUTING. The demo transcript and the release gate's results are unchanged; `eval --strict` passes.
- Tests (50 more, 1,957 in all): bad server settings; the exact command lines; the hash's parts; a name taken from a server; a changed server refused before values and approval; tools from a server in memory, checked like any other; hints ignored; unlisted tools; a pin that doesn't match at start; changes announced both ways; a stream that ends; a change during a call; errors, timeouts, and content that isn't text; a server that asks the user; the example server over stdio as a real child process; the `pin` command and its escaping; the benchmark's rows and target. Each of 24 checks was broken once to confirm a test fails: 21 at first. The test of `pin`'s escaping now uses U+202E, because JSON escapes control characters anyway; the two checks that keep a stopped server stopped hide each other, and breaking both fails a test.
