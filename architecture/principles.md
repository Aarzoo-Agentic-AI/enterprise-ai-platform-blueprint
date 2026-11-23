# Design Principles

The rules every layer follows. When a design choice is unclear, these decide it. When you extend the blueprint, keep them, or record in an ADR why you didn't.

## 1. Independent layers

**What:** each layer stands alone and depends only on the shared contracts, never on another layer.
**Why:** you can adopt one layer without the others, and replace one without breaking the rest.
**In practice:** a layer's `reference/pyproject.toml` lists `eap-contracts` and no other `eap_*` layer.

## 2. One shared interface

**What:** every layer takes a context and returns it with a decision: `allow`, `block`, `transform`, or `flag`.
**Why:** one interface means one pipeline runner, one way to test, and one way to write a plug-in.
**In practice:** see [contracts/](../contracts/) and ADR-0002.

## 3. Composed by configuration

**What:** which layers run, and in what order, is set in configuration, not in code.
**Why:** different tenants and use cases need different pipelines, without a code change or redeploy.
**In practice:** a YAML pipeline config per tenant. Layer numbers (01–13) are for navigation and never set the order.

## 4. Works with any model provider

**What:** no layer assumes a specific vendor, cloud, or model.
**Why:** enterprises use several providers and change them over time.
**In practice:** providers sit behind one adapter interface; the offline mock is the default.

## 5. Opinionated guidance

**What:** design docs say "choose X when…", with trade-offs, rather than describing every option equally.
**Why:** readers come to make a decision, not to read a survey.
**In practice:** every layer's `design.md` has a decision guide and a trade-off table.

## 6. Deliberate failure behavior

**What:** each layer declares whether it fails **open** (the request continues, with a finding) or **closed** (the request is blocked) when it errors or times out.
**Why:** a broken guardrail that silently lets everything through is a security incident; a broken cost meter that blocks every request is an outage.
**In practice:** the pipeline runner applies the layer's `fail_mode`. Defaults: guardrails and sanitization fail closed; metering and observability fail open.

## 7. Multi-tenant by design

**What:** configuration, policies, budgets, vault keys, and logs are kept separate per tenant.
**Why:** one tenant's data, limits, or settings must never affect another's.
**In practice:** every context carries a tenant ID, and every piece of shared state is keyed by it.

## 8. Compliance-aware

**What:** each layer states which framework controls it supports (OWASP Top 10 for LLM Applications, NIST AI RMF, and others where relevant).
**Why:** security and compliance teams need to see which controls exist and what's missing.
**In practice:** mappings live in [governance/](../governance/). They support compliance work; they don't guarantee it.

## 9. Depth before breadth

**What:** finish a few layers well before starting more; mark the rest "Planned".
**Why:** four layers that work are more useful than thirteen half-finished ones.
**In practice:** each layer shows its maturity badge: Planned, Reference, or Working.

## 10. Evidence over claims

**What:** every completed layer backs its design with at least one measured number, a baseline to compare against, and its limitations.
**Why:** "detects prompt injection" means little without a detection rate and a false-positive rate.
**In practice:** results go in [benchmarks/](../benchmarks/), on synthetic data and public datasets.

## 11. Proven extensibility

**What:** the extension story is shown with working plug-ins, not only described.
**Why:** an interface nobody has plugged into is an untested claim.
**In practice:** each layer's `extension-points.md` has a worked example; Sanitization ships a custom detector plug-in.

## Supporting rules

These follow from the principles and apply to all code and docs in the repo:

- **Privacy by default.** Logs and audit records never contain raw prompts or restored personal data. Only synthetic data, or public datasets with no real personal data, is used.
- **The pipeline owns cross-cutting behavior.** Timeouts, fail modes, and the `finally` stage are enforced by the runner, so layers stay simple.
- **The code always runs.** Reference code is small, but `uv run tasks.py demo` works offline, with no API key, on every OS.
