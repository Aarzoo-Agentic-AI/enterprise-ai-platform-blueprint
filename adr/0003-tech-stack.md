# ADR-0003: Tech stack

- **Status:** Accepted
- **Date:** 2026-11-22

## Context

The reference code must be small, run offline on Windows, macOS, and Linux with nothing to install beyond one tool, and use what the AI security and evaluation ecosystem already uses.

## Options considered

| Area | Chosen | Alternatives considered | Why |
|---|---|---|---|
| Language | **Python 3.12+** | Go, TypeScript | Most PII, guardrail, and evaluation tools (Presidio, NeMo Guardrails, Ragas) are Python |
| Packaging and workspace | **uv** with `uv_build` | Poetry, pip + setuptools | Fast, one lockfile for the whole workspace, installs Python itself |
| Data models | **Pydantic v2** | dataclasses, attrs | Validation of the shared types, and FastAPI uses it |
| Concurrency | **asyncio** | threads only | Model calls and streaming are I/O-bound; sync layers still work (see ADR-0002) |
| Lint and format | **ruff** | flake8 + black + isort | One fast tool for all three |
| Type checking | **mypy** (strict, Pydantic plugin) | pyright | Pure Python, installed with the other dev tools; the Pydantic plugin understands models |
| Tests | **pytest** | unittest | Standard, simple for contributors |
| HTTP (gateway, demo) | **FastAPI** + **httpx** | Flask, aiohttp | Async, streaming responses, OpenAPI docs |
| Config | **YAML** | TOML, JSON | Readable pipeline configs |
| Task runner | **`tasks.py`** via `uv run` | Makefile, just | Works on every OS with nothing extra; `make` isn't on Windows by default |
| Diagrams | **Mermaid**, inline in docs | draw.io, images | Renders on GitHub; one source per diagram |
| CI | **GitHub Actions** | – | Where the repo lives; runs on Windows and Linux. Started by hand, because the repo is a blueprint |

## Decision

Use the stack above. The **only** runtime dependency of `eap-contracts` is Pydantic. Heavier tools (for example Presidio) are optional extras of the layer that uses them, never required by the offline demo.

**Not in v0.1:** databases, Redis, Kubernetes, Helm. State is in memory or in local files; production options are documented in each layer's `checklist.md`.

## Consequences

- Contributors need only uv; it installs the right Python and every dependency.
- Teams on other languages use the blueprint as a design reference, or deploy the pipeline as a service (see [deployment-patterns.md](../architecture/deployment-patterns.md)).
- mypy runs in strict mode, so new code needs type hints.
