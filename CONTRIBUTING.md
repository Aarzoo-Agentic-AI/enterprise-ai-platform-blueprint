# Contributing

Thanks for your interest. This project is still being set up for v0.1.

> **Outside contributions open when the license is added, before v0.1.** Until then, issues with questions and feedback are welcome, but pull requests can't be accepted.

## Ways to contribute (from v0.1)

- **Improve a layer's design:** sharper decision guides, trade-offs, threat notes, or checklists.
- **Add a plug-in:** a detector, provider, vault, or policy behind an existing interface.
- **Add a layer:** generate it from the template (see below) and fill in the design first.
- **Add a reference solution:** an end-to-end scenario that combines layers.
- **Report a problem:** broken demo, wrong fact, outdated tooling information.

## Set up

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```
uv sync --all-packages
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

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
