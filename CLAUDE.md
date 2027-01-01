# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A reference architecture for an enterprise AI platform, shown as a working proof of concept: about 70% design docs, 30% small runnable code. It isn't a product. All rights are reserved and pull requests aren't accepted (see the README's License section). Readers are architects and engineers first, then security and risk/compliance.

Progress is tracked in milestones called "days": [PLAN.md](PLAN.md) holds the plan and roadmap, and [LOG.md](LOG.md) records what each day delivered and what comes next. **Update LOG.md in every part of the work**, and keep its Status table and **Next:** line current. [CHANGELOG.md](CHANGELOG.md) has one section per release.

## Commands

Requires uv and Python 3.12+. Everything runs through `tasks.py`, which is the same on every OS:

```
uv sync --all-packages --extra otel --extra mcp  # set up; mypy needs otel and mcp
uv run tasks.py demo                    # the regulated chatbot, offline, with mock models
uv run tasks.py test                    # pytest over the whole workspace
uv run tasks.py lint                    # ruff check, ruff format --check, mypy (strict)
uv run tasks.py links                   # checks every Markdown link and anchor
uv run tasks.py eval --strict           # the release gate (what CI runs)
uv run tasks.py bench [name] [--write]  # sanitization | guardrails | gateway | finops | layers | tools
uv lock --check                         # the lockfile matches every pyproject.toml
```

- One test: `uv run pytest layers/eap_guardrails/reference/tests/test_eap_guardrails_classifier.py -k window`. Pytest runs with `--import-mode=importlib`, so test file names can repeat across layers; `-q` is already in `addopts`.
- `uv sync` without an extra removes it if it was installed. Optional extras are `presidio` (Sanitization), `classifier` (Guardrails), and `mcp` (the Agent / Tool Gateway's MCP servers). The classifier also needs `uv run python -m eap_guardrails fetch protectai-deberta-v3-base-injection-v2`, which downloads into the git-ignored `.eap/models/`. Tests that need an extra or the model are skipped without it.
- `bench --write` needs a benchmark name, because timings differ on every run. Thresholds are fixed before a run, and nothing is tuned on benchmark data.
- New layer: `uv run scripts/new_layer.py <name> "<Title>" --number NN --summary "..."` (add `--maturity planned` for a stub). It generates the layer from [templates/layer/](templates/layer/).
- CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs only by hand (`workflow_dispatch`): sync, lint, links, test, `eval --strict` and the demo on Windows and Linux, plus gitleaks over the history. Don't turn on push triggers.

## Architecture

A **uv workspace** with no installable root. The members are `contracts`, `pipeline`, `providers/*`, `layers/*/reference` and `solutions/*`. Each one is a package named `eap_*`.

- **[contracts/](contracts/) (`eap_contracts`)** is the shared interface: `Context` (the request, as it moves through the layers), `Decision` (allow, transform, flag, block, with reason codes), the `Layer` protocol (`name`, `stage`, `fail_mode`, `timeout_ms`, `process`), `StreamingLayer` (`process_chunk`, `flush`), and the shared reason names such as `budget_exceeded` and `audit_unavailable`. Changing it affects every package. The ADRs in [adr/](adr/) record why it looks the way it does (0002 is the interface, 0004 is streaming).
- **Layers never depend on each other**, only on the contracts. Each pipeline layer package has a loader that builds its layer objects from a YAML config: `load_layers(...)` in most packages, and `load_gateway(config, providers)`, which also returns the model call. For example, Guardrails gives input and output, and Observability gives `audit_gate`, `trace` and `audit`. Evaluation isn't a pipeline layer; it runs a solution's pipeline from outside. Plug-ins are chosen by `type:` in the config and registered inside the layer package. They are never imported from a config.
- **[pipeline/](pipeline/) (`eap_pipeline`)** runs layers by name in four stages, `pre`, `call`, `post` and `finally`, in the order given by a `pipeline.yaml`. `Pipeline(config, layers, call)` matches config names to layer objects, and the stage in the config must match the layer's own stage. Each layer works on a deep copy of the context, with its own timeout and fail mode (open or closed). A block in `pre` or `post` stops the request. In `finally` it can't, so it is recorded as a flag. Streaming `post` layers get the reply chunk by chunk; other `post` layers get it buffered. Layers are shared between requests, so per-request state goes in `context.metadata[layer.name]`.
- **[providers/](providers/)**: `mock` (the default, offline) and `hosted` (OpenAI, Groq, Anthropic and Gemini, tested offline only; `tasks.py live` is the only path that calls them, and never from tests or CI).
- **A solution puts it together.** [solutions/regulated-chatbot/](solutions/regulated-chatbot/) `chatbot.parts()` loads every layer from `configs/*.yaml` and wires the mock models into the gateway. `build()` makes the `Pipeline`. The demo, the HTTP service (`serve.py`, through the gateway's FastAPI service) and the release gate (`evaluate.py`, with `configs/evaluation.yaml`) all start from there.
- **Each layer folder** in [layers/](layers/) has the same docs: `README.md` (with a maturity badge, Reference or Planned), `design.md` (with threat notes and a dated tooling landscape), `extension-points.md` and `checklist.md`. Reference layers also have code in `reference/`. Planned layers have only an interface stub at version 0.0.1. Seven layers are Reference: gateway, sanitization, guardrails, finops, observability, evaluation and tool_gateway. The Agent / Tool Gateway isn't a pipeline layer: an agent's runtime calls it for each tool call, and `McpServers` connects the MCP servers its config pins.
- **[governance/](governance/)**: the platform threat model, plus the OWASP LLM Top 10 and NIST AI RMF 1.0 mappings.

## Tests that tie docs to code

Some tests check the docs, so changing a doc or a number can fail them:

- [tests/test_readme.py](tests/test_readme.py): every number in the root README's "Measured numbers" table must appear in the same layer's row of [benchmarks/README.md](benchmarks/README.md).
- [governance/tests/test_threat_model.py](governance/tests/test_threat_model.py): every Reference layer's design threat notes must be copied word for word into [governance/threat-model.md](governance/threat-model.md), with an expected count. Adding a Reference layer means adding it to `LAYERS` there.
- The regulated chatbot's tests check the checked transcript `demo-output.txt`, and check that the README quotes the release gate's totals.
- The release gate compares against known failures listed by check ID, each with a reason, in `configs/evaluation.yaml`. A fixed known failure fails `--strict` until its entry is removed. A new known failure is added only with its reason, and the LOG says why.

## Rules that apply to every change

- **Data:** use only synthetic data, or public datasets confirmed to contain no real personal data and recorded in [benchmarks/DATASETS.md](benchmarks/DATASETS.md). If that can't be confirmed, don't use it. Public dataset rows and model weights are never committed.
- **What output may hold:** logs, audit records, spans, metrics and reports hold IDs, codes and counts only. They never hold raw prompts, replies, restored personal data, or provider error text (use the error type). Printed output never shows local absolute paths.
- **Secrets:** real keys go only in the git-ignored `.env`, never in `.env.example`. pre-commit runs ruff and gitleaks.
- **Facts in the docs** (tooling landscapes, OWASP, NIST, MCP) must be public, checkable, and dated with the day they were checked.
- **Significant design choices** get an ADR in [adr/](adr/).
- **Line endings:** text files are stored with LF (`.gitattributes`). On Windows, write files with `newline="\n"`.
- **Owner-only actions:** tags, releases, visibility, and anything posted outside the repo are done by the owner.
