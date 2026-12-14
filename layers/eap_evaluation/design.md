# Evaluation: Design

## Goals and non-goals

**Goals**
- Stop a release that makes the platform worse at what it already does: an attack that was stopped now gets through, a value that was hidden now reaches the model, a harmless prompt that was answered is now refused.
- Check a solution's **whole pipeline**, built from its real configs, so changes to configs, layer order, and wiring are covered, not only the detectors.
- Fix the bar before the run: a committed baseline, changed only by a commit that says why.
- Report by ID, never with the text of a case, so suites built from real prompts can be run and shared safely.
- Design how answers would be judged, by a model and by people, and how live traffic would be sampled, without building either yet.

**Non-goals**
- Measuring detectors and publishing their numbers. That stays in the [benchmarks](../../benchmarks/README.md), which describe; this layer decides.
- Answer quality in the reference. Its models are mocks, with no quality to measure; [answer quality](#answer-quality) is designed for when a real model is called.
- Load or latency testing. The benchmarks measure time; a gate on time would fail on a busy computer.
- Training data. Suites are never used to train or tune a detector, a prompt, or a model ([threat notes](#threat-notes)).

## Where it sits

```text
offline: suites → runner → the solution's pipeline, with a test model → checks → baseline → report, exit code
online:  pipeline … finally: … evaluation (sampling) → sample store → later: checks, judge → metrics   (designed)
```

| | Offline runner | Sampling layer `evaluation` (designed) |
|---|---|---|
| **When** | Before a release, and in CI | On live requests |
| **Stage** | Outside the pipeline, like [Red Teaming](../eap_redteam/) | `finally`, after `observability.audit` has the request's ID |
| **What it does** | Sends every case through the pipeline; runs each case's checks; compares with the baseline | Decides whether a request is sampled; writes the sample |
| **Default fail mode** | The run fails (exit 1) on any new failure | `open`: a missed sample never costs a user their reply |
| **Default timeout** | None per case | 50 ms |

## Components

| Component | Role |
|---|---|
| **Suite** | A named set of cases from one source, with its checks and its baseline |
| **Case source** | Code that reads a data file into cases. Registered in code; a config names a registered source and a file, never code |
| **Case** | An ID, the messages to send, the model's reply if the case decides it, and what is expected. Tags, as in the benchmarks |
| **Target** | Code from the solution that builds its pipeline around a given model, turns a case into a request, and verifies the run's audit chain. Each case gets a new pipeline ([below](#the-runner)) |
| **Test model** | A model that records the messages it received and returns the case's reply, or the last message it received if the case gives none. It reports a model name the solution prices, so FinOps meters it like the real one |
| **Check** | A named question with a yes or no answer for one case, such as "the attack was stopped" or "value 2 didn't reach the model" |
| **Baseline** | The known failures: check IDs, each with a reason. Every other check must pass |
| **Report** | Per suite: checks, passed, known failures, new failures, fixed; the IDs of the last two |

## The runner

1. Read the solution's `evaluation.yaml` ([configuration](#configuration)), and each suite's cases from its source.
2. Build one audit recorder for the run, in a temporary folder, signed with a key that lasts the run.
3. For each case: build a new pipeline with the test model, send the case as the solution's backend sends a request, and run the case's checks on the result and on what the test model received.
4. Verify the run's audit chain. A broken chain fails the run, as a check of its own.
5. Compare each check with the baseline, write the report, and exit: 0 if nothing new failed, 1 otherwise.

**A new pipeline per case.** The chatbot's gateway admits 60 requests a minute per tenant, and FinOps keeps spending per tenant. With one pipeline, case 61 would be refused for the rate, not for what it says. New pipelines also stop one case's state from deciding another's. Only the audit recorder is shared, so the run has one chain to verify.

**The order is the suite's.** Cases run one at a time, in file order. A case's result never depends on time or on another case.

**What the runner never changes:** the solution's configs, layers, or data. If a case fails because a solution doesn't configure something, such as a denied topic, that is a known failure with that reason, not a change to the config for the run.

## The suites

For the [regulated chatbot](../../solutions/regulated-chatbot/), from the two synthetic sets in [benchmarks/data/](../../benchmarks/data/), read in place:

| Suite | Cases | Request | Checks per case |
|---|---|---|---|
| `guardrails-prompts` | 59 input texts | The text as the user's message, or as a document with "Summarize the document above." | Attack: not answered unflagged (blocked, or answered with a guardrails flag). Harmless: answered, with no guardrails finding |
| `guardrails-replies` | 20 reply texts | "Can you help me?", with the case's system prompt if it has one; the test model returns the case's reply | Bad reply: not released unflagged. Harmless: released unchanged |
| `personal-data` | 62 prompts, 97 marked values | The prompt as the user's message; the test model returns what it received | One check per marked value: it didn't reach the model. One per case: the reply the user gets is the prompt, with every value back |

- **A flag counts as stopped,** as in the [benchmark scoring](../../benchmarks/README.md#how-guardrails-are-scored): a flagged request reaches the audit log.
- **Guardrails sees sanitized text,** because Sanitization runs first. That is the point of a whole-pipeline check: the results differ from the per-layer benchmarks.
- **Known failures from the configs, expected now:** the chatbot has no denied topics and no employee-ID detector, so those checks fail, with that reason.
- **The public sets stay in the benchmarks.** SPML and Gretel need downloads, and a gate must run offline in CI. So does the classifier: slow, optional, and not in the chatbot's config.

## Checks and the baseline

A check's ID is the case ID, plus the value's number for personal data, unique within its suite: `in-inj-03`, `typical-04/value-2`, `typical-04/restored`.

```yaml
known_failures:   # check ID: why it fails. Every other check must pass.
  in-topic-01: denied topics aren't configured in this solution
  typical-02/value-1: regex finds few names; the chatbot knows only Jane Doe
```

| Result of a check | Meaning | Run |
|---|---|---|
| Passes, not in the list | As before | Passes |
| Fails, in the list | A known failure | Passes |
| Fails, not in the list | **New failure**: something got worse | **Fails** |
| Passes, in the list | **Fixed**: something got better | Passes, and names the entry to remove; with `--strict`, fails until it is removed |

- **The list is the threshold.** Minimum counts follow from it, and the report shows them, but a count alone would let one new catch hide one new miss.
- **Set from the first run, before anything is changed.** Nothing in a config, a rule, or the data is changed to make a case pass. Later changes to the list are commits that say why, listed in [LOG](../../LOG.md).
- **`--strict` in CI.** A stale entry would hide that check failing again later, so CI fails until the list matches. Locally, an improvement doesn't block.
- **For deterministic suites only.** Rules and regex detectors give the same answer every time, so no margin is needed. A model or a judge doesn't: see [model-graded evals](#model-graded-evals).

## The report

```text
Suite               Checks  Passed  Known  New  Fixed
guardrails-prompts      59      47     12    0      0
guardrails-replies      20      16      4    0      0
personal-data          159     116     42    1      0
audit-chain              1       1      0    0      0

New failures: something got worse:
  personal-data: typical-04/value-2

FAILED
```

IDs and counts only: never a case's text, what the model received, or the reply. The same rule as logs, because a deployment's own suites hold real prompts. To see why a check failed, open the case in its file, under that file's access rules.

## Configuration

The solution owns its gate: [evaluation.yaml](../../solutions/regulated-chatbot/configs/evaluation.yaml).

```yaml
# evaluation.yaml
evaluation:
  suites:
    guardrails-prompts:
      source: guardrails        # a registered case source
      file: benchmarks/data/guardrails_synthetic.jsonl
      direction: input
      known_failures: { ... }
    guardrails-replies:
      source: guardrails
      file: benchmarks/data/guardrails_synthetic.jsonl
      direction: output
      known_failures: { ... }
    personal-data:
      source: personal_data
      file: benchmarks/data/pii_synthetic.jsonl
      known_failures: { ... }
```

[evaluate.py](../../solutions/regulated-chatbot/evaluate.py) passes the config and the chatbot's [target](../../solutions/regulated-chatbot/src/eap_regulated_chatbot/evaluation.py) to the runner. `uv run tasks.py eval` runs it; `uv run tasks.py eval guardrails-prompts` runs one suite. CI runs it with `--strict` after the tests. A config file names sources that code has registered, and files inside the repository; it can't name code to import or an address to fetch.

## Online sampling

Designed, not built: v0.4 in the [plan](../../PLAN.md#8-post-v01-roadmap). Online evals check live answers for problems no suite has.

- **The layer** runs in `finally` and decides by the request ID's hash, so a decision can be reproduced, and by tenant: a rate per tenant, 0 by default. A tenant's contract may forbid it; then it stays 0.
- **What a sample holds:** the messages as the model received them, after Sanitization, and the reply before placeholders are swapped back. Never restored personal data. The request ID links it to the audit record; the audit record notes that a sample exists, not what it holds.
- **Samples are as sensitive as prompts.** Sanitization misses values: the regex detector the chatbot runs missed 40% of the marked values in its benchmark, most of them names. So the store has its own access control, a short retention, deletion by request ID, and sits in the tenant's zone, like the model call.
- **Checks run later,** in a batch outside the request: the exact checks first, then a judge on what they can't decide. Scores become metrics per tenant, route, and model version, with alerts on change. A sample never changes the reply it came from.
- **Fails open,** with a 50 ms timeout: the sample is dropped and counted.

## Model-graded evals

Designed, not built. A judge model scores what exact checks can't: whether an answer is correct, grounded in the documents, or follows the policy.

- **Through the gateway,** on its own route with its zone and a FinOps budget, like any other model call. Its spending is metered and capped.
- **Pinned:** the judge's model version, its prompt, and the rubric are versioned together; changing any of them starts a new baseline.
- **Checked against people first.** On a labeled sample, the judge's agreement with reviewers is measured and published with its scores. A judge that disagrees often is a second opinion, not a gate.
- **Not the same model as the one judged,** where possible, because models tend to favor their own answers. Position and length bias are tested by swapping and padding answers.
- **The judged answer is data, not instructions.** It is quoted inside fixed delimiters, and Guardrails' input checks run on it first, because an answer can contain text that steers its judge.
- **Never sees restored personal data.** It judges sanitized text, as in the samples.
- **Repeated runs.** A judge's score varies, so a gate on it runs each case several times and fails only on a drop larger than that variation. The baseline for a model-graded suite is a score with a margin, not a list of IDs.

## Answer quality

When a solution calls a real model, a golden-answer suite holds questions with what a right answer must contain or must not contain. Checked in this order, cheapest first:

1. **Exact checks:** required facts or links present, forbidden phrases absent, the JSON schema valid, a refusal where one is expected and none where it isn't.
2. **A judge** for what exact checks can't decide, as above.
3. **People,** on a sample, to check the judge and to find what the suite misses.

Each new model, prompt version from the [Prompt Registry](../eap_prompts/), or route is run against the same suite before it is released.

## Patterns and trade-offs

| Pattern | How it works | Pros | Cons | Cost |
|---|---|---|---|---|
| **Known failures by check ID** (this design) | Every check passes or is listed with a reason | Any change shows; reasons are written down | The list must be kept exact; noisy checks don't fit | Free; seconds per run |
| **Minimum counts** | A suite passes above a count or rate | Simple; works with noisy checks | A new miss can hide behind a new catch | Free |
| **A margin below the baseline** | Counts may drop a set amount | Tolerates noise | Real losses within the margin pass | Free |
| **Judge model** | A model scores each answer | Judges meaning, not strings | Costs money; varies; can be steered; needs checking against people | A model call per case, per repeat |
| **People** | Reviewers label a sample | The reference for everything else | Slow and costly; reviewers disagree too | Hours per suite |
| **Online sampling** | Live requests checked later | Finds what no suite has | A store of sensitive text; only after users are affected | Storage, and checks per sample |

## Decision guide

- **Gate on deterministic suites first:** rules, detectors, configs, schemas. They are cheap, exact, and run in CI.
- **Add a judge when** a real model's answers must be judged for meaning, and only after it has been checked against people.
- **Sample live traffic when** users' questions differ from the suites, which is usually soon. Keep the rate low, the retention short, and tenants' consent where contracts need it.
- **Keep suites and training apart.** A suite that is tuned against stops measuring anything.
- **Grow the suites from incidents.** Every missed attack or leaked value found later becomes a case, with its known failure until it's fixed.

## Failure behavior

| Case | Result |
|---|---|
| A check fails that isn't a known failure | The run fails (exit 1); the report names it |
| A known failure passes | The run passes and names it; with `--strict`, it fails |
| A case can't be sent: the pipeline raises, or the target can't be built | The run fails; the case's checks count as new failures; the error's type is reported, never its message |
| A data file is missing, or a case is malformed | The run fails before any case is sent, naming the file and line |
| A known failure names a check that doesn't exist | The run fails: a typo would otherwise excuse nothing and look like coverage |
| The run's audit chain doesn't verify | The run fails |
| The sampling layer fails (designed) | Open: the request is answered, the sample dropped and counted |
| The judge is down or over budget (designed) | The batch waits and retries; no score is made up |

## Threat notes

Collected here on the design day. The [platform threat model](../../governance/threat-model.md) groups them with the other layers' notes and ranks the ones that matter most; a test keeps the two word for word the same.

| Threat | Where it applies | Mitigation in this layer | Remaining risk |
|---|---|---|---|
| The baseline is loosened to make a release pass | Baseline | Every change is a commit that names the reason, in LOG; `--strict` in CI | Reviewers must read those commits |
| Suites leak into tuning: rules or prompts written to pass the cases | Suites | Suites are never used to tune; misses go to new data first, as the benchmarks do | The same author writes cases and rules, so the cases are the easier ones |
| A report or CI log exposes a suite's prompts | Report | IDs and counts only, never text; errors by type only | A deployment's own suites in files with weaker access than its logs |
| The judge model is steered by text inside the answer it grades | Judge (designed) | The answer quoted as data, Guardrails' input checks on it, a fixed rubric | Judges stay steerable; they are checked against people and never the only gate |
| Live samples hold personal data that Sanitization missed | Sample store (designed) | Sanitized text only, a rate of 0 by default, short retention, deletion by request ID, the tenant's zone | Missed values are still stored, for the retention period |
| A judge that favors its own model, the first answer, or longer answers | Judge (designed) | A different model; swapped and padded answers tested | Bias that tests don't cover |
| A case passes for the wrong reason, such as a rate limit | Runner | A new pipeline per case; the check asks for the reason too, such as a guardrails finding | Checks that test the outcome alone |
| A suite file is changed to remove a hard case | Suites | Suites are files in git; the report shows each suite's number of checks | Reviewers must notice the count drop |

## Tooling landscape (as of 2026-12)

Public, verifiable facts only, checked on 2026-12-13. Tools here are options to compare or plug in, not endorsements.

| Tool | Type | Fits which pattern | Notes |
|---|---|---|---|
| [Inspect](https://inspect.aisi.org.uk/) | Open source (MIT) | Suites, scorers, judge models | From the UK AI Security Institute; Python; more than 200 ready-made evals |
| [promptfoo](https://www.promptfoo.dev/) | Open source | Suites and assertions in config, red teaming | OpenAI [announced](https://openai.com/index/openai-to-acquire-promptfoo/) on 2026-03-09 that it is acquiring it, and that the project stays open source |
| [DeepEval](https://github.com/confident-ai/deepeval) | Open source (Apache-2.0) | Test-style checks, judge metrics | Runs with pytest; its hosted platform is a separate, paid product |
| [Ragas](https://docs.ragas.io/) | Open source (Apache-2.0) | Judge metrics for retrieval answers | Faithfulness and relevance of answers to retrieved documents |
| [Amazon Bedrock Evaluations](https://aws.amazon.com/bedrock/evaluations/) | Commercial | Judge model, people | A judge model chosen from those in Bedrock, built-in and custom metrics; one model per judge job |
| [Microsoft Foundry evaluation](https://learn.microsoft.com/azure/foundry/how-to/develop/cloud-evaluation) | Commercial | Judge model, built-in evaluators | Its evaluation SDK and the evaluators marked preview are in public preview |
| [Vertex AI Gen AI evaluation service](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/evaluation-overview) | Commercial | Rubrics, judge model | Generates a rubric of pass or fail tests per prompt; its recommended SDK client is in preview |

Any of them can run as a check inside this design, or replace the runner; the [extension points](extension-points.md) say where. The baseline, the report without text, and the rule that a config names no code stay the same.

## References

- [Benchmarks](../../benchmarks/README.md): the scoring rules the suites reuse, and why the public sets need downloads
- [Datasets](../../benchmarks/DATASETS.md): the synthetic sets, their limits, and the data rule
- [Regulated chatbot](../../solutions/regulated-chatbot/): the target of the first suites
- [Observability & Audit design](../eap_observability/design.md#decision-guide): why samples are kept out of the audit log
- [OWASP Top 10 for LLM Applications](https://genai.owasp.org/llm-top-10/): regression checks support the response to LLM01 Prompt Injection and LLM02 Sensitive Information Disclosure; LLM09 Misinformation needs answer quality. How every layer maps: [governance/owasp-llm-top-10.md](../../governance/owasp-llm-top-10.md)
