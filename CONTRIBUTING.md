# Contributing

Thanks for your interest. Questions and feedback through issues are welcome.

> **Pull requests aren't accepted.** The repository isn't licensed for reuse: all rights are reserved (see [License](README.md#license)). It is shared to present an approach, and there is no promise of support or fixes.

## Useful feedback

- **A layer's design:** a decision guide, trade-off, threat note, or checklist that could be sharper.
- **Something wrong:** a broken demo, a wrong fact, or outdated tooling information.

The rest of this page is how the repository itself is built and checked.

## Set up

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```
uv sync --all-packages --extra otel --extra mcp
uv run tasks.py test
uv run tasks.py lint
uv run tasks.py links
uv run tasks.py eval
uv run tasks.py bench
```

`eval` is the release gate ([Evaluation](layers/eap_evaluation/)). If a change fixes a known failure, remove its entry from [evaluation.yaml](solutions/regulated-chatbot/configs/evaluation.yaml); if it adds one, list it only with a reason, in the same commit, and say why in [LOG.md](LOG.md).

The `otel` extra (OpenTelemetry's SDK) is needed for the type check of Observability & Audit's adapter, and the `mcp` extra (the MCP SDK) for the type check of the Agent / Tool Gateway's MCP servers and for `bench tools`; without them, their tests are skipped. Add `--extra presidio` for the Presidio detector, as CI doesn't. For the guardrails classifier, add `--extra classifier` and run `uv run python -m eap_guardrails fetch protectai-deberta-v3-base-injection-v2` once (a 739 MB download, kept in the git-ignored `.eap/models/`); without them, the one test that runs the real model is skipped.

To catch formatting problems and secrets before each commit, turn on pre-commit once per machine:

```
uv run pre-commit install
```

## CI (off by default)

[.github/workflows/ci.yml](.github/workflows/ci.yml) is a reference: it runs the checks above and the demo on Windows and Linux, and scans the repo and its history for secrets. Since this is a blueprint, **it doesn't run automatically**.

- **Run it by hand:** on GitHub, **Actions → CI → Run workflow**.
- **Run it on every push:** uncomment the lines under `on:` in that file.

## Add a layer

Every layer uses the same structure, generated from [templates/layer/](templates/layer/):

```
uv run scripts/new_layer.py cache "Semantic Cache" --number 09 --summary "Reuses answers to similar prompts, kept separate per tenant."
```

- This creates `layers/eap_cache/`: the folder is named after the layer's package.
- Use `--maturity planned` for a placeholder (README and interface stub only).
- The layer's code lives in `layers/eap_<name>/reference/src/eap_<name>/`. The `--number` appears in docs for navigation only.

## Rules

1. **Layers are independent.** A layer depends only on the shared contracts, never on another layer.
2. **The code must run.** Keep reference code small, and keep tests and lint passing.
3. **Decisions are recorded.** Significant design choices get an ADR in [adr/](adr/).
4. **Facts are verifiable.** Tooling comparisons state only public, checkable facts and carry a date.
5. **No real personal data, no secrets.** See the data rule in [SECURITY.md](SECURITY.md).
6. **Write for practitioners.** Prefer "choose X when…" guidance over general descriptions.
