# ADR-0001: Repository structure and package naming

- **Status:** Accepted
- **Date:** 2026-11-22 (pipeline location added 2026-11-23)

## Context

The blueprint has 13 independent layers, shared contracts, providers, and reference solutions. Readers must be able to adopt one layer without the others, and every layer must look the same so the repo reads as one framework. The code must be importable Python with valid package names.

## Options considered

| Option | Pros | Cons |
|---|---|---|
| **A. One repo, uv workspace, one package per layer** | One place to read and clone; each layer installs and versions on its own; one lockfile | Workspace tooling to learn |
| B. One repo, one big package | Simplest to build | Layers can't be adopted separately; easy to create hidden dependencies between layers |
| C. One repo per layer | Strongest separation | Hard to read as one architecture; 13+ repos to maintain |

For layer folder names:

| Option | Pros | Cons |
|---|---|---|
| Numbered, e.g. `03-sanitization-tokenization/` | Layers listed in order on GitHub | Not a valid Python name, so folder and package names differ |
| **Package name, e.g. `eap_sanitization/`** | Folder, distribution, and import names always match | GitHub lists layers alphabetically |

## Decision

- **One repository with a uv workspace.** Each layer's code is its own package in `layers/eap_<name>/reference/`, picked up by the workspace glob `layers/*/reference`. Contracts, providers, and solutions are workspace members too.
- **Layer folders are named after their package:** `layers/eap_<name>/`, with distribution `eap-<name>` and import `eap_<name>`. All packages use the `eap_` prefix (Enterprise AI Platform).
- **Layer numbers (01–13) appear in docs only,** for navigation. They never set the order layers run in; the pipeline configuration does.
- **Every layer is generated from `templates/layer/`** with `scripts/new_layer.py`, so all layers share one structure. Generated test files are named `test_eap_<name>.py` so they never clash.
- **The request pipeline is its own package:** `pipeline/` (`eap-pipeline`, import `eap_pipeline`). It isn't a layer, every solution shares it, and keeping it out of `contracts/` keeps the contracts small. It is the request pipeline, not CI/CD.
- **Providers** live in `providers/<name>/`, with distribution `eap-provider-<name>`.
- **Dependency rule:** a layer depends on `eap-contracts` and on no other layer.

## Consequences

- Teams can copy or install a single layer with only `eap-contracts` alongside it.
- `uv sync --all-packages` is needed to install every member; plain `uv sync` installs only the root.
- The layer order is shown in the README tables, not in the folder listing.
- Changing the template changes only layers generated afterwards; existing layers are updated by hand.
