# Enterprise AI Platform Blueprint

**A reference architecture and extensible framework for production AI systems.**

Independent layers (AI gateway, sanitization and tokenization, guardrails, FinOps, and more), each with a solution design, decision guides, interfaces, and a minimal runnable skeleton you can extend for your own use cases.

> 🚧 **Work in progress, heading to v0.1.** See [PLAN.md](PLAN.md) for the plan and roadmap.

<!-- Day 15: demo recording, main architecture diagram, and benchmark table go here, at the top. -->

## Start here

| If you are… | Start with | Then |
|---|---|---|
| **An enterprise or solution architect** | [architecture/](architecture/) | Each layer's `design.md` |
| **A platform or AI engineer** | [contracts/](contracts/) and [solutions/](solutions/) | Each layer's `reference/` and `extension-points.md` |
| **On a security or AppSec team** | [governance/](governance/) (threat model, OWASP LLM Top 10 mapping) | The Guardrails and Sanitization & Tokenization layers |
| **On a risk, compliance, or governance team** | [governance/](governance/) (OWASP and NIST AI RMF mappings) | Each layer's `checklist.md` |

## What this is, and isn't

**It is:**
- A **reference architecture** for enterprise AI platforms, organized as **independent layers**.
- A **framework**: shared interfaces and thin reference code to fork and extend.
- A **portfolio of independent layers**: pick the ones you need and adapt them.

**It isn't:**
- A production-ready product.
- A finished implementation of every layer.
- A replacement for existing tools. It shows how to combine them.

About **70% design** (architecture, decision guides, trade-offs, checklists) and **30% code** (interfaces, a thin pipeline, one small working example per layer). The code is small, but it always runs.

## Why this repo

Strong single-purpose tools already exist, such as LiteLLM, NeMo Guardrails, Guardrails AI, Presidio, and OPA. This repo doesn't compete with them; it shows how to fit them together:

- **One shared interface and a configured pipeline**, so layers can be swapped and combined.
- **Decision guides:** when to use which approach or tool, and why.
- **Enterprise concerns across every layer:** multi-tenancy, FinOps, governance mapping, fail-open vs. fail-closed.
- **Reference solutions:** complete scenarios, not isolated features.

Existing tools appear as **plug-in options** behind the shared interfaces.

## Layers

| # | Layer | Purpose | Maturity |
|---|---|---|---|
| 01 | [AI Gateway](layers/eap_gateway/) | One API, routing, fallback, streaming, rate limits | 🟢 Reference |
| 02 | [Validation](layers/eap_validation/) | Input/output schema checks, size and token limits | ⚪ Planned |
| 03 | [Sanitization & Tokenization](layers/eap_sanitization/) | Personal data detection; masking, redaction, reversible tokenization | 🟢 Reference |
| 04 | [Guardrails](layers/eap_guardrails/) | Prompt injection, jailbreaks, topic control, output safety | 🟢 Reference |
| 05 | [Policy Engine](layers/eap_policy/) | Rules per tenant, role, and data class | ⚪ Planned |
| 06 | [Evaluation](layers/eap_evaluation/) | Offline and online evals, regression checks | ⚪ Planned |
| 07 | [Observability & Audit](layers/eap_observability/) | Tracing, metrics, audit log | ⚪ Planned |
| 08 | [FinOps](layers/eap_finops/) | Metering, pricing, budgets, cost allocation | 🟢 Reference |
| 09 | [Semantic Cache](layers/eap_cache/) | Reuses answers to similar prompts, per tenant | ⚪ Planned |
| 10 | [Prompt Registry](layers/eap_prompts/) | Versioned prompt templates | ⚪ Planned |
| 11 | [Identity & Access](layers/eap_identity/) | SSO/OIDC, API keys, service accounts | ⚪ Planned |
| 12 | [Agent / Tool Gateway](layers/eap_tool_gateway/) | Tool allowlists, argument checks, sandboxing | ⚪ Planned |
| 13 | [Red Teaming](layers/eap_redteam/) | Automated attack suites against the pipeline | ⚪ Planned |

**Maturity levels:** ⚪ Planned (README and interface stub) · 🟢 Reference (design docs, runnable skeleton, at least one measured number) · 🔵 Working (extended implementation with plug-ins). Production-ready is left to adopters.

Layer numbers are for navigation only; the pipeline configuration sets the order layers run in.

## Repository layout

| Folder | What's in it |
|---|---|
| [architecture/](architecture/) | How the layers fit together, principles, request flow, deployment patterns |
| [contracts/](contracts/) | Shared interfaces every layer implements |
| [pipeline/](pipeline/) | The request pipeline (not CI/CD) that runs the layers around the model call |
| [providers/](providers/) | Model providers: an offline mock, and optional hosted ones |
| [layers/](layers/) | One folder per layer, all with the same structure |
| [solutions/](solutions/) | Reference solutions that combine layers end to end |
| [benchmarks/](benchmarks/) | Measured results and the datasets behind them |
| [governance/](governance/) | Framework mappings, threat model, disclaimer |
| [adr/](adr/) | Architecture Decision Records |
| [templates/](templates/) | The standard layer template |
| [scripts/](scripts/) | Helper scripts, such as the layer generator |
| [.github/workflows/](.github/workflows/) | Reference CI; off by default (see [CONTRIBUTING.md](CONTRIBUTING.md#ci-off-by-default)) |

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```
git clone https://github.com/Aarzoo-Agentic-AI/enterprise-ai-platform-blueprint.git
cd enterprise-ai-platform-blueprint
uv run tasks.py demo
```

The demo is the [regulated chatbot](solutions/regulated-chatbot/) reference solution: a bank's support chatbot behind the four core layers. It runs offline with no API key. It shows allowed, blocked, and streamed requests, and a model outage, with the real gateway, sanitization, and guardrails layers. To see how an organization would use it, read the [real-world example](pipeline/README.md#real-world-example). To call it over HTTP, as an application would, see [Try it over HTTP](pipeline/README.md#try-it-over-http).

## Governance

[governance/](governance/) maps the layers to the [OWASP Top 10 for LLM Applications](governance/owasp-llm-top-10.md) and the [NIST AI RMF](governance/nist-ai-rmf.md), and holds the [platform threat model](governance/threat-model.md).

> The mappings in this repository show how each layer can **support** controls in frameworks such as the OWASP Top 10 for LLM Applications, NIST AI RMF, the EU AI Act, and ISO/IEC 42001. They are **guidance, not a guarantee of compliance**, and are not legal advice. Each organization must assess its own obligations with its compliance and legal teams.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Questions and feedback through issues are welcome; pull requests aren't accepted.

## Security

See [SECURITY.md](SECURITY.md) for how to report a vulnerability and the rules for data in this repo.

## License

No license is granted. Copyright 2026 Aarzoo-Agentic-AI. All rights reserved.

This repository is shared to present an approach. You may read it, and view and fork it on GitHub as GitHub's Terms of Service allow, but not copy, modify, or reuse it elsewhere without written permission. It is provided as is, without warranty of any kind. The public datasets used by the benchmarks aren't included and keep their own licenses, listed in [DATASETS.md](benchmarks/DATASETS.md).
