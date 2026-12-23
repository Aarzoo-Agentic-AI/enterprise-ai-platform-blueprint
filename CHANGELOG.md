# Changelog

Notable changes per release. Versions follow [semantic versioning](https://semver.org/); before 1.0, a minor release may change the shared contracts.

## v0.2.0 (2026-12-16)

Adds a tamper-evident audit log with traces, a model-based injection check beside the rules, a release gate in CI, and the design of the layer between agents and their tools. Still a proof of concept, on the same terms as v0.1.0: not a product, no support or promise of fixes, not meant for production use, and no license granted; see [License](README.md#license).

### Included

- **Observability & Audit**, now Reference (`eap-observability` 0.2.0): a hash-chained audit log in daily files, with signed checkpoints and a `verify` command; a gate that blocks requests with `audit_unavailable` after a failed write, until a write succeeds; spans and metrics after each request, with OpenTelemetry's GenAI attribute names and OpenTelemetry as the optional `otel` extra. Records, spans, and metrics hold IDs, codes, and counts, never prompts, replies, or personal data. See [layers/eap_observability/](layers/eap_observability/).
- **Guardrails classifier** (`eap-guardrails` 0.2.0): a small open prompt-injection model (ProtectAI DeBERTa v3, Apache-2.0), run locally with ONNX Runtime as the optional `classifier` extra. It is pinned by commit and file hashes, downloaded once with `python -m eap_guardrails fetch`, never stored in the repo, and off in the demo. Measured against the rules on the same data: 31 of 34 synthetic attacks caught (rules: 24), and 6 of 25 harmless prompts flagged (rules: 0); p50 63 ms per short prompt on a CPU. See the [benchmark](benchmarks/results/guardrails.md#rules-and-the-classifier-side-by-side).
- **Evaluation**, now Reference (`eap-evaluation` 0.2.0): a release gate that replays the synthetic sets through the regulated chatbot's whole pipeline, with a test model, against a baseline of known failures, each with its reason: 239 checks, 58 of them known failures. `uv run tasks.py eval` runs it, and CI runs it with `--strict`. Sampling in production, a judge model, and golden-answer suites are designed, not built. See [layers/eap_evaluation/](layers/eap_evaluation/).
- **Agent / Tool Gateway design**, with MCP: allowlists per tenant and role, argument checks against each tool's schema, risk classes set by the operator, approval by a person bound to the exact call, MCP servers listed and pinned, sandbox options, limits, an audit record per call, and 15 threat notes. Documents only; the code comes in v0.3, and the layer stays Planned. See [layers/eap_tool_gateway/](layers/eap_tool_gateway/).
- **Shared contracts** (`eap-contracts` 0.2.0): `audit_unavailable` as a shared reason name. The AI Gateway's HTTP service (`eap-gateway` 0.2.0) answers it with 503.
- **Reference solution** (`eap-regulated-chatbot` 0.2.0): the [regulated chatbot](solutions/regulated-chatbot/) runs Observability & Audit around the four core layers. The demo prints the trace of one request and ends by verifying its audit chain; the HTTP service answers 503 while the log can't be written. The solution owns its release gate.
- **Benchmarks:** the time per layer re-measured with the audit log in the pipeline (a whole allowed request: p50 1.99 ms with a mock model), and the classifier beside the rules. See [benchmarks/](benchmarks/README.md).
- **Governance:** the [threat model](governance/threat-model.md) covers the six Reference layers, with 79 threats and a new group for release checks; the [OWASP](governance/owasp-llm-top-10.md) and [NIST AI RMF](governance/nist-ai-rmf.md) mappings are updated. NIST's draft successor to AI RMF 1.0 is noted; the mapping stays on 1.0 until it is final.
- **Versions:** the root project and the packages changed since v0.1.0 are at 0.2.0. The pipeline, the providers, Sanitization, and FinOps are unchanged at 0.1.0, and the seven Planned layers stay at 0.0.1.

### Known limits

- The default checks are still regex and rules, with the misses measured in v0.1.0. The classifier catches more but flags harmless text (6 of 25 synthetic prompts, 12 of 150 public ones, 4 of 9 replies) and takes seconds for long documents on a CPU, so it is meant to start with `flag`. It covers English prompt injection only, not jailbreaks, and 15 of its training datasets aren't named.
- The audit checkpoints are kept on the same host, signed with a key from the environment: whoever controls the host can rewrite the log and its checkpoints. Records after the last checkpoint can be deleted unnoticed; `verify` reports how many there are. Write-once storage, an asymmetric signer, and a write-ahead record are designed, not built.
- The release gate uses a test model and the synthetic sets only. It catches regressions in the checks, not wrong answers, and 58 of its checks are known failures.
- The Agent / Tool Gateway is a design only.
- State is still kept per process, in memory or in local files: the token vault, the rate limits, the spend store, and the audit log.
- Identity, the policy engine, output validation, and the other Planned layers are still stubs.
- Hosted model providers are tested offline only. The cloud detectors and guardrail checks (AWS, Azure, Google Cloud) are stubs, moved to v0.3.
- The numbers come from small datasets and from one computer, with a mock model.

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
