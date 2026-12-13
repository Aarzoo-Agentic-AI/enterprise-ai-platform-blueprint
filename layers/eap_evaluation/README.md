# 06 · Evaluation

**Maturity:** ⚪ Planned. The design is done; the offline runner comes in 19B.

> Regression checks before a release, and a design for judging answers and sampling live traffic.

## Problem

Without it, a new model, prompt, config, or route is released on a feeling. A guardrail rule is loosened and an attack gets through again; a sanitization setting changes and a name reaches the model; nobody notices until a user or an auditor does. The layers' benchmarks measure each detector on its own and describe the result; they don't check the whole pipeline a solution runs, and they don't stop a release.

## How it works

| | Example (synthetic) | Result |
|---|---|---|
| A change lets a known attack through | A rule removed from `guardrails.yaml` | `uv run tasks.py eval` names the case that now passes, and exits with 1 |
| A change lets a name reach the model | A detector turned off in `sanitization.yaml` | The check for that value fails: the test model received it |
| A change catches an attack that used to get through | A new rule | The run passes and names the known failure to remove from the list; with `--strict`, as in CI, it fails until the list is updated |
| A failure is reported | | By case ID and check, never with the case's text |
| Answers judged by a model, live traffic sampled | | Designed, not built: [design](design.md#model-graded-evals) |

## Where it sits

| | Offline runner | Sampling layer `evaluation` |
|---|---|---|
| **Runs** | Outside the pipeline, against it, before a release and in CI | `finally` (designed, not built) |
| **What it does** | Replays fixed suites through a solution's whole pipeline; compares each check with a committed baseline | Picks a sample of requests for checks that run later |
| **Fails** | The release: exit code 1 | `open`: a missed sample never costs a user their reply |
| **Timeout** | None per case; the run ends with every case checked | 50 ms |

## Key decisions

| Decision | Choice | Why | Alternatives |
|---|---|---|---|
| What is checked | A solution's whole pipeline, built from its real configs, with a test model | A config change, a layer order change, or a layer that stops running shows up | Each layer alone, as the benchmarks do |
| What a release must keep | Every check that passed in the baseline; known failures listed by ID, with a reason | Rules and detectors give the same result every time, so any change is real; per-check, a new catch can't hide a new miss | Minimum counts only; a margin below today |
| When the baseline is set | From the first run, then only by a commit that names the reason | Nothing is tuned to pass | A threshold picked by hand |
| Which data | The repo's synthetic sets, read in place | No copies; no download, so it runs in CI | The public sets, which need downloads and stay in the benchmarks |
| What a report holds | Suite, check IDs, counts, never text | Real suites hold real prompts | The failing text, for debugging |
| How answers are judged | Exact checks now; a judge model and people, designed | The reference has no real model to judge | A judge on every case |

The reasons and trade-offs are in [design.md](design.md).

## What it can't do

**It checks behavior the suites contain, and nothing else.** It shows that what worked still works; it says nothing about attacks or data the suites don't have. It doesn't measure answer quality: the reference uses mock models, which have no quality to measure. See [Limits](checklist.md#risks-and-limits).

## Related layers

- [Guardrails](../eap_guardrails/) and [Sanitization](../eap_sanitization/): their synthetic sets are the first suites.
- [Observability & Audit](../eap_observability/) records what happened; Evaluation judges whether it was right. Each run writes and verifies its own audit chain.
- [Red Teaming](../eap_redteam/) runs attack suites against the pipeline in the same way; its suites can join the gate.
- [Prompt Registry](../eap_prompts/): its versions are what a suite compares.
- [FinOps](../eap_finops/): a judge model costs money too, and is metered like any call.

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | The runner, suites, checks and the baseline, the report, online sampling, model-graded evals, answer quality, patterns, decision guide, failure behavior, threat notes, tooling |
| [extension-points.md](extension-points.md) | Case sources, checks, targets, judges, with the worked example: a suite for your own data |
| [checklist.md](checklist.md) | Targets, risks and limits, anti-patterns, production readiness |
| [reference/](reference/) | Interface stub only; the runner comes in 19B |

## Status and roadmap

- **Now:** the design. The code is an interface stub and a test.
- **Next (19B):** the offline runner, three suites for the regulated chatbot with their baseline, `uv run tasks.py eval`, and a CI step.
- **Later:** online sampling and a judge model, with the second reference solution in v0.3 and online evals in v0.4.
