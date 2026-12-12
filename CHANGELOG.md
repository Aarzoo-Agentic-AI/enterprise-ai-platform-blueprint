# Changelog

Notable changes per release. Versions follow [semantic versioning](https://semver.org/); before 1.0, a minor release may change the shared contracts.

## v0.1.0 (2026-12-11)

The first release: a proof of concept that presents an approach to an enterprise AI platform. It isn't a product, has no support or promise of fixes, and isn't meant for production use. No license is granted; see [License](README.md#license).

### Included

- **Shared contracts** (`eap-contracts` 0.1.0): the async layer interface with streaming hooks, the request context, and decisions (allow, transform, flag, block). See [ADR-0002](adr/0002-shared-interface.md) and [ADR-0004](adr/0004-streaming.md).
- **Pipeline:** runs layers in the `pre`, `call`, `post`, and `finally` stages from configuration, with a timeout and a fail mode per layer, and a minimal audit step that writes JSON lines without raw prompts or personal data. See [pipeline/](pipeline/).
- **Providers:** an offline mock model, the default, and adapters for OpenAI, Groq, Anthropic, and Gemini, tested offline. See [providers/](providers/).
- **Four Reference layers**, each with a design, decision guide, extension points, checklist, runnable code, tests, and measured numbers:
  - [AI Gateway](layers/eap_gateway/): routing, fallback, admission and rate limits, streaming, and an HTTP service.
  - [Sanitization & Tokenization](layers/eap_sanitization/): a regex detector, Presidio as an optional extra, a custom detector as the worked extension example, and reversible tokenization per tenant.
  - [Guardrails](layers/eap_guardrails/): input and output rules for prompt injection, jailbreaks, denied topics, link hosts, and leaked system prompts, including streamed replies.
  - [FinOps](layers/eap_finops/): a budget check and a meter, with spend kept in memory, or in SQLite through an example store.
- **Nine Planned layers:** a README and an interface stub each, at version 0.0.1. See [layers/](layers/).
- **Reference solution:** the [regulated chatbot](solutions/regulated-chatbot/), run offline with `uv run tasks.py demo`, with architecture and sequence diagrams and a checked transcript.
- **Benchmarks:** detection and false-positive rates, precision and recall, and time per layer, on synthetic data and samples of public synthetic datasets. See [benchmarks/](benchmarks/README.md) and [DATASETS.md](benchmarks/DATASETS.md).
- **Governance:** the [OWASP Top 10 for LLM Applications](governance/owasp-llm-top-10.md) mapping (2025, with the 2026 numbers), the [platform threat model](governance/threat-model.md), and the [NIST AI RMF 1.0](governance/nist-ai-rmf.md) mapping, with a disclaimer.
- **Architecture docs** and **ADRs 0001 to 0004**: structure and package naming, the shared interface, the tech stack, and streaming.
- **Tooling:** `tasks.py` for the demo, tests, lint, link check, and benchmarks; pre-commit with a secret scan; and a [reference CI workflow](.github/workflows/ci.yml), started by hand.

### Known limits

- The detectors are regex and rules: on a sample of public synthetic data, regex finds about half the personal data values, and the rules catch 27% of injection-style attacks. Names and addresses need Presidio or another model.
- The numbers come from small datasets, partly written by the same author as the rules, and from one computer with a mock model.
- State is in memory or in local files, per process: the token vault, the rate limits, the spend store, and the audit log.
- No identity, policy engine, output validation, observability, or tamper-evident audit log yet: those layers are Planned.
- Hosted model providers are tested offline only.
