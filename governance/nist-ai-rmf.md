# NIST AI RMF: functions → layers and evidence

Where this repository gives an organization something to point to for each category of the NIST AI Risk Management Framework, and what it must still do itself.

> **Disclaimer:** this mapping shows how the layers can **support** the framework. It is guidance, not a guarantee of compliance, and not legal advice. See [the disclaimer](README.md#disclaimer).

## Version

This mapping uses **[AI RMF 1.0](https://www.nist.gov/itl/ai-risk-management-framework)** (NIST AI 100-1, January 2023), with the category titles from its [Core](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/). On 2026-12-09 NIST released a [draft successor](https://www.nist.gov/news-events/news/2026/12/nist-drafts-updated-super-intelligence-risk-management-framework-seeks), which it names the Super Intelligence Risk Management Framework 2.0 (SI RMF 2.0), with comments open until 2027-02-08. NIST says the draft is backward-compatible with 1.0 and keeps its four functions; this mapping hasn't been checked against it (checked on 2026-12-13). Map it again when the final version is published.

The framework is about how an organization manages AI risk, so much of it is people and process. A platform can give evidence for some categories, help with others, and do nothing for the rest. Coverage says which:

- **Evidence here:** the repository has something you can show for it: code, tests, measured numbers, or a document.
- **Helps:** the repository gives part of it, or a starting point.
- **Organizational:** nothing a platform can do; it is the organization's work.

Each category is named by its NIST identifier, with its title shortened.

## Govern

A culture of risk management: policies, accountability, and third parties.

| Category | In short | Where this repo helps | Coverage |
|---|---|---|---|
| GOVERN 1 | Policies, processes, procedures, and practices for AI risk are in place | Each layer's production-readiness checklist, such as the [AI Gateway's](../layers/eap_gateway/checklist.md#production-readiness-checklist); the [data rule](../SECURITY.md#data-rule); pipeline configs under version control and review. Your own AI policy is left to you | Helps |
| GOVERN 2 | Accountability: teams and individuals are responsible and trained | Every audit record names the tenant and the caller; budgets are set per tenant. Naming the owners is left to you | Helps |
| GOVERN 3 | Workforce diversity, equity, inclusion, and accessibility | – | Organizational |
| GOVERN 4 | A culture that considers and communicates AI risk | The [threat model](threat-model.md), each layer's risks and limits, and the stated limits of every benchmark | Helps |
| GOVERN 5 | Engagement with relevant AI actors | How to [report a vulnerability](../SECURITY.md#reporting-a-vulnerability). Engaging users and affected people is left to you | Organizational |
| GOVERN 6 | Policies for risks from third-party software and data | Routes and zones allowed per tenant in the [gateway](../layers/eap_gateway/); pinned dependencies in [uv.lock](../uv.lock); cloud detectors and checks off by default; the guardrails classifier's model pinned in code by commit and file hashes ([classifier.py](../layers/eap_guardrails/reference/src/eap_guardrails/classifier.py)); every public dataset's source, license, and checks in [DATASETS.md](../benchmarks/DATASETS.md) | Evidence here |

## Map

The context: what the system is for, what it depends on, and whom it affects.

| Category | In short | Where this repo helps | Coverage |
|---|---|---|---|
| MAP 1 | Context is established and understood | The [regulated chatbot](../solutions/regulated-chatbot/)'s scenario and [architecture](../solutions/regulated-chatbot/README.md#architecture); the threat model's [scope](threat-model.md#scope). Your own system's context is left to you | Helps |
| MAP 2 | The AI system is categorized | Model tiers (light, standard, frontier) per route in the [gateway design](../layers/eap_gateway/design.md#model-tiers). Classifying your system is left to you | Helps |
| MAP 3 | Capabilities, goals, benefits, and costs are understood against benchmarks | Cost per request and budgets from [FinOps](../layers/eap_finops/), checked against [hand-worked prices](../benchmarks/results/finops.md); time added per layer in [results](../benchmarks/results/layers.md) | Evidence here |
| MAP 4 | Risks are mapped for all components, third parties included | The [threat model](threat-model.md#threats-by-target) by target, and the [OWASP mapping](owasp-llm-top-10.md) | Evidence here |
| MAP 5 | Impacts on individuals, groups, organizations, and society | Personal data kept from the model by [Sanitization & Tokenization](../layers/eap_sanitization/). An impact assessment is left to you | Helps |

## Measure

Methods and metrics, and tracking them over time.

| Category | In short | Where this repo helps | Coverage |
|---|---|---|---|
| MEASURE 1 | Methods and metrics are identified and applied | Scoring rules decided before the code, for [guardrails](../benchmarks/README.md#how-guardrails-are-scored) and [sanitization](../benchmarks/README.md#how-sanitization-is-scored); synthetic and public datasets in [DATASETS.md](../benchmarks/DATASETS.md) | Evidence here |
| MEASURE 2 | The system is evaluated for trustworthy characteristics | Detection and false-positive rates for [guardrails](../benchmarks/results/guardrails.md), precision and recall for [sanitization](../benchmarks/results/sanitization.md), time added by each layer. The rules and the optional classifier measured side by side on the same texts. A release gate replays the synthetic sets through the reference solution's whole pipeline: 239 checks, each passing or listed as a known failure with a reason ([Evaluation](../layers/eap_evaluation/)). It uses a test model, so answer quality isn't measured; that is designed there, not built | Helps |
| MEASURE 3 | Identified risks are tracked over time | The audit records which layer decided what, for every request; tests fail if the published numbers no longer match the code; the release gate's baseline in [evaluation.yaml](../solutions/regulated-chatbot/configs/evaluation.yaml) changes only in commits that give the reason, and CI fails with `--strict` until a fixed known failure is removed. [Observability & Audit](../layers/eap_observability/) exports the metrics; dashboards and alerts are set up in the monitoring tool | Helps |
| MEASURE 4 | Feedback on how well the measurement works | Each benchmark states its limits; the [progress log](../LOG.md) records measurements that were wrong and how they were fixed | Helps |

## Manage

Acting on the risks: priorities, treatments, third parties, and response.

| Category | In short | Where this repo helps | Coverage |
|---|---|---|---|
| MANAGE 1 | Risks from Map and Measure are prioritized and responded to | The threat model's [ranked risks](threat-model.md#the-risks-that-matter-most) | Evidence here |
| MANAGE 2 | Strategies to maximize benefits and minimize negative impacts | Layers that block before the model and before the user; [fail modes](../pipeline/README.md) set per layer, closed for the checks; per-tenant budgets | Evidence here |
| MANAGE 3 | Risks from third-party entities are managed | Ordered fallback with the same bar for every model, refusals never moved to another model ([fallback rules](../layers/eap_gateway/design.md#fallback-rules)); provider error text never passed on ([hosted providers](../providers/README.md#hosted)) | Evidence here |
| MANAGE 4 | Treatments, response and recovery, and communication are documented and monitored | Audit records and the budget block (429 over HTTP) give a trail to start from; `verify` shows whether the audit log was changed, and the audit gate stops new requests while records can't be written ([Observability & Audit](../layers/eap_observability/)). Incident response and recovery plans are left to you | Helps |

## Generative AI Profile

NIST also publishes the [Generative AI Profile](https://doi.org/10.6028/NIST.AI.600-1) (NIST AI 600-1, July 2024), a companion to the AI RMF for generative AI. It is not mapped here action by action. The [OWASP mapping](owasp-llm-top-10.md) and the [threat model](threat-model.md) cover its security and privacy concerns for this platform; read the profile itself for the rest.

## Not mapped

The EU AI Act and ISO/IEC 42001 are not mapped. Which of their requirements apply depends on the system and the organization, and needs a legal and compliance review; this platform can give evidence for some of them, such as logging and risk management, but not replace that review. The [disclaimer](README.md#disclaimer) applies to them too.

## Sources

- [NIST AI Risk Management Framework](https://www.nist.gov/itl/ai-risk-management-framework), and the [AI RMF Core](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/) (checked on 2026-12-08)
- [NIST AI 100-1: AI RMF 1.0](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf)
- [NIST's announcement of the draft SI RMF 2.0](https://www.nist.gov/news-events/news/2026/12/nist-drafts-updated-super-intelligence-risk-management-framework-seeks) (checked on 2026-12-13)
- [NIST AI 600-1: Generative AI Profile](https://doi.org/10.6028/NIST.AI.600-1)
