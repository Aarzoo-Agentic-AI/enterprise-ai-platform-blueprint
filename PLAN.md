# Enterprise AI Platform Blueprint — Project Plan

- **Repository:** `enterprise-ai-platform-blueprint`
- **GitHub description:** "Enterprise AI Platform Blueprint: a reference architecture and extensible framework for production AI systems"
- **GitHub topics:** `ai-gateway`, `llm-security`, `guardrails`, `pii`, `finops`, `reference-architecture`, `ai-governance`
- **Package prefix:** `eap_` (Enterprise AI Platform), for example `eap_contracts`, `eap_gateway`

> **A reference architecture and extensible framework for production AI systems.**
> Independent layers (gateway, sanitization, guardrails, FinOps, and more), each with solution design, decision guides, interfaces, and a minimal runnable skeleton that others can extend for their own use cases.

---

## 1. Vision & Positioning

### What this is
- A **reference architecture** for enterprise AI platforms, organized as **independent layers**.
- A **high-level framework**: shared interfaces plus thin reference code that people can fork and extend.
- A **portfolio of independent layers** that teams can pick from and adapt to their own use cases.

### What this is not
- Not a production-ready product.
- Not a fully finished implementation of every layer.
- Not a replacement for existing tools. It shows how to combine them.

### Who it's for
| Audience | Priority | What they need from it | Where to start |
|---|---|---|---|
| **Enterprise / solution architects** | Primary | Layer designs, decision guides, trade-offs, and governance mapping to adapt for their organization | `architecture/`, then each layer's `design.md` |
| **Platform and AI engineers** | Primary | Shared interfaces and runnable skeletons to fork and extend | `contracts/`, `solutions/`, each layer's `reference/` and `extension-points.md` |
| **Security and AppSec teams** | Secondary | Threat model, guardrail and sanitization patterns, and the OWASP LLM Top 10 mapping to review or harden AI systems | `governance/` (threat model, OWASP mapping), then `layers/eap_guardrails/` and `layers/eap_sanitization/` |
| **Risk, compliance, and governance teams** | Secondary | Control mappings and checklists to see which controls exist and what's missing | `governance/` (OWASP and NIST AI RMF mappings, disclaimer), then each layer's `checklist.md` |

Secondary audiences are served by content already in the plan. v0.1 adds no extra work for them beyond a **"Start here" by role** section in the README.

### Why this repo (how it differs)
Strong single-purpose tools already exist: LiteLLM (gateway), NeMo Guardrails and Guardrails AI (guardrails), Presidio (PII detection), OPA (policy). This repo does not compete with them. It adds what they don't:
- **The architecture that ties the layers together:** one shared interface and a configured pipeline, so layers can be swapped and combined.
- **Decision guides:** when to use which approach or tool, and why.
- **Enterprise concerns across all layers:** multi-tenancy, FinOps, governance mapping, fail-open vs. fail-closed.
- **Reference solutions:** complete solutions for real scenarios, not isolated features.

Existing tools appear as **plug-in options** behind the shared interfaces, not as competitors.

### Content balance: **70% design / 30% code**
| Design (70%) | Code (30%) |
|---|---|
| Architecture docs, solution designs, diagrams | Shared interfaces (`contracts/`) |
| Decision guides and trade-off tables | Thin pipeline that chains the layers |
| Patterns, extension points, NFRs | One minimal working example per layer (~100–300 lines) |
| Risks, limits, production-readiness checklists | Tests + CI + small benchmarks |
| Governance and compliance mapping | One runnable end-to-end reference solution demo |

**Rule:** the 30% code must run. Small, but never broken.

### Success measures
**At launch (v0.1):**
- `git clone` then `uv run tasks.py demo` works in **under 5 minutes** on Windows, macOS, and Linux, with **no API key**.
- Each core layer publishes **at least one real number** (accuracy, detection rate, or latency), measured on a **public dataset** as well as the synthetic one where one exists, with its **limitations** stated.
- At least **one working plug-in** proves the "swap in your own component" claim: a small **custom detector plug-in** (always), plus the **Presidio adapter** behind the sanitization interface (target; can move to v0.2 if behind).

**Within 30 days of launch:**
- 2 blog or LinkedIn posts published (launch post + one deep dive on a layer).
- Feedback from at least 3 people outside the project (issues, comments, or reviews).
- Stars and forks tracked as a signal, not as a goal.

---

## 2. Design Principles

1. **Independent layers.** Each layer stands alone and depends only on the shared interfaces, never on other layers.
2. **One shared interface.** Every layer takes a request/response context and returns a decision: `allow`, `block`, `transform`, or `flag`.
3. **Composable.** Layers chain into a pipeline that is configured, not hard-coded.
4. **Works with any model provider.** No lock-in to one vendor, cloud, or tool.
5. **Opinionated guidance.** Decision guides ("choose X when…"), not generic descriptions.
6. **Fail-open vs. fail-closed** is a deliberate, documented choice for each layer.
7. **Multi-tenant by design.** Configuration, policies, and data are kept separate per tenant.
8. **Compliance-aware.** Each layer maps to the OWASP LLM Top 10, NIST AI RMF, EU AI Act, and ISO 42001 where relevant.
9. **Depth before breadth.** Finish a few layers well and mark the rest "planned".
10. **Evidence over claims.** Every core layer backs its design with at least one measured number, compared against a baseline and tested on data the author did not write.
11. **Proven extensibility.** The extension story is shown with at least one working adapter, not only described.

---

## 3. Layers

| # | Layer | Purpose | v0.1 Scope |
|---|---|---|---|
| 01 | **AI Gateway** | One API, routing, fallback, streaming, rate limits | 🟢 In depth |
| 02 | **Validation** | Input/output schema checks, size and token limits | ⚪ Planned |
| 03 | **Sanitization & Tokenization** | PII/PHI/PCI detection; masking, redaction, reversible tokenization, vault | 🟢 In depth |
| 04 | **Guardrails** | Prompt injection, jailbreaks, topic control, output safety, leak prevention | 🟢 In depth |
| 05 | **Policy Engine** | Rules per tenant/role/data class (OPA / Cedar) | ⚪ Planned |
| 06 | **Evaluation** | Offline/online evals, LLM-as-judge, regression checks in CI | ⚪ Planned |
| 07 | **Observability & Audit** | OTel tracing, metrics, tamper-evident audit log | 🟢 Reference since v0.2 (v0.1 had a **minimal audit step** that writes JSON lines to a local file, so the `finally` stage had something to record to) |
| 08 | **FinOps** | Metering, pricing catalog, cost allocation, budgets, cost-aware routing, forecasting | 🟢 In depth (meter + budget check in v0.1; forecasting and cost-aware routing code may move to v0.2) |
| 09 | **Semantic Cache** | Reuses answers to similar prompts, kept separate per tenant | ⚪ Planned |
| 10 | **Prompt Registry** | Versioned prompt templates, A/B testing | ⚪ Planned |
| 11 | **Identity & Access** | SSO/OIDC, API keys, service accounts | ⚪ Planned |
| 12 | **Agent / Tool Gateway** | Tool allowlists, argument checks, MCP control, sandboxing | 🟢 Reference since v0.3 (designed in v0.2) |
| 13 | **Red Teaming** | Automated attack suites against the pipeline | ⚪ Planned |

**Future candidates:** Data Residency & Retention, Model Lifecycle / Registry, Human-in-the-Loop Review, RAG with access control.

> **Note:** layer numbers are for navigation only. They do not set the order layers run in; the pipeline configuration does (see Section 6).

### Maturity levels (shown as a badge per layer)
- **Planned:** README + interface stub only
- **Reference:** design docs + minimal runnable skeleton + at least one measured number
- **Working:** extended implementation with plugins and tests
- **Production-ready:** out of scope for this repo (left to adopters)

---

## 4. Tech Stack

Recorded as **ADR-0003** on Day 3.

| Area | Choice | Why |
|---|---|---|
| Language | **Python 3.12+** | Most AI security, evaluation, and PII tools are in Python |
| Packaging | **uv** (workspace) | Fast, one lockfile, simple monorepo setup |
| Code quality | **ruff** (lint + format), **mypy** (strict, with the Pydantic plugin) | Fast, standard, pure Python, easy in CI |
| Tests | **pytest** | Standard; simple to run for contributors |
| HTTP (gateway, demo) | **FastAPI** + **httpx** | Async, streaming support, OpenAPI docs for free |
| Data models | **Pydantic v2** | Shared interface types with validation |
| Concurrency | **asyncio** (async-first contracts) | Gateway calls and streaming are I/O-bound; sync layers are wrapped by the pipeline |
| Optional plug-ins | **Presidio** (as an optional extra: `uv sync --extra presidio`) | Proves extensibility without making the offline demo depend on it |
| Config | **YAML** | Readable pipeline configuration |
| Diagrams | **Mermaid** | Renders on GitHub, easy to change |
| Task runner | **`tasks.py`** run with uv (`uv run tasks.py demo`, `test`, `bench`, `lint`) | One command per action; works on Windows, macOS, and Linux with nothing to install beyond uv (no `make` needed) |
| CI | **GitHub Actions** (reference; started by hand) | Lint, types, tests, link check, gitleaks |
| Docs site (optional) | **MkDocs Material** | Only if time allows; GitHub markdown is enough for v0.1 |

**Not in v0.1:** databases, Kubernetes/Helm, Redis. Use in-memory or SQLite versions and document the production options instead.

---

## 5. Repository Structure

```
enterprise-ai-platform-blueprint/
├── README.md                     # Vision, layer map, navigation, maturity table, quickstart
├── PLAN.md                       # This file
├── CONTRIBUTING.md               # How to add a layer, pattern, or implementation
├── SECURITY.md                   # How to report issues; data rule: synthetic data or public datasets without real personal data only
├── (no LICENSE)                  # Day 15: all rights reserved; see "Licensing" below
├── .env.example                  # Placeholder settings only; real keys go in .env (git-ignored)
├── .gitattributes                # LF line endings on every OS
├── templates/
│   └── layer/                    # The standard layer template (source for every layers/ folder)
├── scripts/
│   ├── check_links.py            # Checks links between files (uv run tasks.py links)
│   └── new_layer.py              # Generates a layer folder from templates/layer (Days 5–12)
├── tasks.py                      # Cross-platform task runner: uv run tasks.py demo / test / bench / lint / links
├── .pre-commit-config.yaml       # ruff and gitleaks before each commit (optional)
├── pyproject.toml                # uv workspace root
├── uv.lock                       # Locked dependency versions (committed)
├── architecture/
│   ├── overview.md               # Big picture: how the layers fit together
│   ├── principles.md             # Design principles
│   ├── reference-flow.md         # Request lifecycle through all layers (sequence diagram)
│   ├── deployment-patterns.md    # Library vs. sidecar vs. gateway vs. service mesh
│   └── diagrams/                 # Exported images; Mermaid sources live inline in the docs
├── contracts/                    # Shared interfaces (package: eap_contracts): Context, Decision, Layer, streaming hooks
├── pipeline/                     # The request pipeline (not CI/CD): runs layers around the model call (package: eap_pipeline)
├── providers/
│   ├── mock/                     # Offline mock model provider (default for demos and tests)
│   └── hosted/                   # Optional hosted providers: OpenAI, Groq, Anthropic, Gemini (Day 8C-8D)
├── layers/
│   ├── eap_cache/                  # 09 Semantic Cache
│   ├── eap_evaluation/             # 06 Evaluation
│   ├── eap_finops/                 # 08 FinOps
│   ├── eap_gateway/                # 01 AI Gateway
│   ├── eap_guardrails/             # 04 Guardrails
│   ├── eap_identity/               # 11 Identity & Access
│   ├── eap_observability/          # 07 Observability & Audit
│   ├── eap_policy/                 # 05 Policy Engine
│   ├── eap_prompts/                # 10 Prompt Registry
│   ├── eap_redteam/                # 13 Red Teaming
│   ├── eap_sanitization/           # 03 Sanitization & Tokenization
│   ├── eap_tool_gateway/           # 12 Agent / Tool Gateway
│   └── eap_validation/             # 02 Validation
├── solutions/                    # Reference solutions: end-to-end scenarios that combine layers
│   └── regulated-chatbot/        # v0.1 reference solution (runs offline with the mock provider)
├── benchmarks/                   # Results table for all layers; synthetic datasets; public datasets are listed with sources, licenses, pinned versions, and a "no real personal data" check, and downloaded when needed
├── governance/                   # OWASP LLM Top 10, NIST AI RMF mappings (+ disclaimer), platform threat model
├── adr/                          # Architecture Decision Records
└── .github/workflows/            # Reference CI, started by hand: lint, types, tests, link check, gitleaks
```

### Standard layer template (same in every layer folder)

Kept small for v0.1 so it fits the time available. Files can be split out in later versions once they grow.

```
layers/eap_<name>/
├── README.md              # 1-page summary: problem, where it sits, key decisions, maturity badge, measured numbers
├── design.md              # Components, data flow, sequence diagram, patterns & trade-offs,
│                          #   decision guide ("choose X when…"), tooling landscape (dated)
├── extension-points.md    # Where and how to plug in your own components, with one worked example
├── checklist.md           # NFRs (latency, scale, availability, security), risks & limits,
│                          #   anti-patterns, production-readiness checklist
└── reference/             # Interface + minimal runnable skeleton (~100–300 lines), tests, small benchmark
    ├── pyproject.toml     # Workspace member, e.g. name = "eap-sanitization"
    ├── src/eap_sanitization/
    ├── adapters/          # Optional plug-ins (e.g. presidio/), installed as extras
    └── tests/
```

### Package naming (decided on Day 1)

Each layer folder is named after its package (`layers/eap_<name>/`), so the folder, distribution, and import names always match. Layer numbers (01–13) are kept in docs for navigation only; they are not part of folder names, so GitHub lists layer folders alphabetically.

| Folder | Distribution name | Import name |
|---|---|---|
| `contracts/` | `eap-contracts` | `eap_contracts` |
| `pipeline/` | `eap-pipeline` | `eap_pipeline` |
| `providers/mock/` | `eap-provider-mock` | `eap_provider_mock` |
| `providers/hosted/` | `eap-provider-hosted` | `eap_provider_hosted` |
| `layers/eap_gateway/reference/` | `eap-gateway` | `eap_gateway` |
| `layers/eap_validation/reference/` | `eap-validation` | `eap_validation` |
| `layers/eap_sanitization/reference/` | `eap-sanitization` | `eap_sanitization` |
| `layers/eap_guardrails/reference/` | `eap-guardrails` | `eap_guardrails` |
| `layers/eap_policy/reference/` | `eap-policy` | `eap_policy` |
| `layers/eap_evaluation/reference/` | `eap-evaluation` | `eap_evaluation` |
| `layers/eap_observability/reference/` | `eap-observability` | `eap_observability` |
| `layers/eap_finops/reference/` | `eap-finops` | `eap_finops` |
| `layers/eap_cache/reference/` | `eap-cache` | `eap_cache` |
| `layers/eap_prompts/reference/` | `eap-prompts` | `eap_prompts` |
| `layers/eap_identity/reference/` | `eap-identity` | `eap_identity` |
| `layers/eap_tool_gateway/reference/` | `eap-tool-gateway` | `eap_tool_gateway` |
| `layers/eap_redteam/reference/` | `eap-redteam` | `eap_redteam` |

### Licensing

**Timing:** the license is chosen and added on **Day 15**, before launch. Until then the repo has no license, which means all rights are reserved: people can view it but not reuse it. Don't accept outside contributions before the license is in place.

**Decided on Day 15:** no license. The repo stays all rights reserved, copyright 2026 `Aarzoo-Agentic-AI`: it is shared to present an approach, not for reuse, and outside pull requests aren't accepted. The two options below were considered and not chosen.

**Options to decide between on Day 15:**

1. **Apache-2.0 for everything (recommended).** One license for code and docs; the simplest legal review in enterprises. Files: `LICENSE` + `NOTICE`.
2. **Apache-2.0 for code + CC BY 4.0 for docs.**
   - **Apache-2.0:** everything under `contracts/`, `pipeline/`, `providers/`, `layers/*/reference/`, `solutions/*/` code, `scripts/`, and `benchmarks/` code.
   - **CC BY 4.0:** all Markdown docs and diagrams.
   - **Code snippets inside docs** are also available under Apache-2.0, so readers can copy them into their code.

Either way, **public datasets** keep their original licenses, listed in `benchmarks/DATASETS.md`, and the copyright holder (your name or the `Aarzoo-Agentic-AI` organization) is decided at the same time.

### Data rule

- Only **synthetic data** or **public datasets that contain no real personal data** (for example, datasets that are themselves synthetically generated).
- Before adding a public dataset, check its documentation and a sample of rows, and record in `benchmarks/DATASETS.md` how it was generated and why it contains no real personal data.
- If that can't be confirmed, don't use the dataset.
- Public dataset rows aren't stored in the repo: record the link, exact version, checksum, and how the sample is chosen, and download it when the benchmark runs.

---

## 6. Shared Interface (concept)

Every layer implements the same small contract:

- **Context:** request ID, tenant, user/principal, messages, metadata, findings collected from earlier layers.
- **Decision:** `allow` | `block` | `transform` | `flag`, plus reasons and latency.
- **Layer:** a name, a stage (`pre` / `post` / `finally`; a package that works in two stages provides one layer per stage, e.g. `sanitization` and `sanitization.detokenize`), a `fail_mode` (`open` / `closed`), a `timeout_ms`, and an **async** `process(context) → (context, decision)` method.

### Runtime rules (decided on Day 3, recorded in ADR-0002)

- **Async-first.** `process` is `async`. A layer with sync code is wrapped by the pipeline (run in a thread), so layer authors can write either.
- **How decisions combine.** Precedence is **`block` > `transform` > `flag` > `allow`**. The first `block` stops the `pre`/`post` chain. `transform` changes the context passed to the next layer. `flag` adds findings without changing anything. Every layer's findings build up in `context.findings` in order, so later layers and the audit log see all of them.
- **Errors and timeouts.** The pipeline runner, not each layer, wraps every layer call with its `timeout_ms`. On an exception or timeout it applies that layer's `fail_mode`: `closed` → `block` with reason `layer_error` or `layer_timeout`; `open` → `flag` with the same reason, and the request continues. Defaults: guardrails and sanitization are `closed`; FinOps metering and observability are `open`.
- **Always-run stage.** A `finally` stage runs on **every** path: allowed, blocked, or error. FinOps metering and the audit step live here, because every request needs an audit record, and many blocked requests still cost money (a reply blocked in `post` was already generated; model-based checks use tokens even when they block in `pre`).
- **Minimal audit step (v0.1).** Writes one JSON line per request (request ID, tenant, decisions, findings, token counts, latency) to a local file. It never writes raw prompts or restored PII, only tokenized text and finding types. The full Observability & Audit layer (OTel, tamper-evident log) replaces it later through the same interface.
- **Contract versioning.** `eap-contracts` follows semver from `0.1.0`. Breaking changes need a new ADR and a minor version bump while below `1.0`.

### Streaming (decided on Day 3, recorded as ADR-0004)

Streaming affects the Gateway, output guardrails, and detokenizing, so it is part of the contract from the start:

- Post-stage layers can implement the optional **`StreamingLayer`** methods: **`process_chunk(context, chunk) → (text, decision)`**, and **`flush(context) → (text, decision)`** at the end of the stream, which returns any text still held back.
- Layers that don't implement them (e.g., output schema checks) get the full response; the pipeline buffers from that layer onward, so non-streaming `post` layers go last.
- Detokenizing keeps a **small look-ahead buffer**, so a token split across two chunks is still restored correctly.
- A `block` decision mid-stream **stops the stream** and returns a policy message.
- Output guardrails on streams check a **sliding window** of recent text, not single chunks, so a phrase split across chunks is still caught.

### Tokenization design decisions (recorded in the layer's `design.md`)

- **Token format and stability.** Tokens look like `<PERSON_1>`, numbered within a scope: **one request by default, or one session** (tenant + principal + session ID). Deterministic per-tenant tokens (which allow joins and analytics) are documented as a trade-off, not built.
- **Detectors are chosen in a config file** (`sanitization.yaml`). Only finding data is swappable; merging, tokens, vault, and restoring stay in the layer. v0.1: regex (code), Presidio (adapter), and **stubs with config examples** for AWS Comprehend, AWS Bedrock Guardrails, and Azure Language. Working AWS and Azure adapters come in v0.2. If a detector fails, the request is blocked; there is no silent fallback.
- **Regex misses most names and addresses.** The default finds names only from a list or after cues such as "my name is"; the docs say so and the benchmark measures it.
- **Tokens aren't restored inside URLs,** so a prompt injection can't leak a value through a link.
- **The model may change tokens.** LLMs sometimes rewrite `<PERSON_1>` as "Person 1" or drop the brackets, which makes detokenizing silently fail. The layer adds a short "keep placeholders exactly as written" system instruction, uses a tolerant matcher when restoring, and **flags** any tokens it could not restore. The mock provider includes replies with altered tokens to test this.
- **Scope of leak checks.** Output leak checks run on tokenized text. Messages in the context when `pre` runs are tokenized, but PII that enters later (for example, provider-side retrieval or tool calls) is not; `design.md` states this limit and points to the Agent / Tool Gateway layer.
- **Vault.** In-memory for v0.1, with keys scoped per tenant. Production options (Redis + KMS envelope encryption, HashiCorp Vault) are documented, not built.

### Guardrails design decisions (recorded in the layer's `design.md`)

- **Checks are chosen in a config file** (`guardrails.yaml`), separately for input and output, in the order they run. v0.1: rules (code), and **stubs with config examples** for the cloud services: AWS Bedrock Guardrails (`ApplyGuardrail`), Azure AI Content Safety (Prompt Shields), and Google Cloud Model Armor. A stub checks its settings, then refuses to run. Working cloud adapters come in v0.2.
- **No credentials in the config.** Each cloud uses its own standard sign-in: an IAM role (AWS), a managed identity (Azure), a service account (Google Cloud).
- **A cloud check sends the text to that vendor.** The text has placeholders instead of personal data by then, but each cloud check has a **zone**, as model targets do, and the checks of one route must be acceptable for the same data.
- **Each check has its own timeout and fails closed** by default, so a cloud outage blocks requests; `design.md` says when failing open is acceptable.
- **Answers map to block, flag, or allow.** An answer the adapter doesn't know counts as a block.
- **Cheap checks first.** The decision guide says when to run the rules before a cloud check, and what each cloud call adds in time and cost.

### FinOps design decisions (recorded in the layer's `design.md`)

- **Two layers:** `finops.budget_check` in `pre`, right after admission, fails closed; `finops.meter` in `finally`, before `audit`, fails open. The meter runs on every path, because blocked replies can cost money too.
- **Prices are the operator's,** in `finops.yaml`, per million input and output tokens, with `prices_as_of`. The repo ships **example prices only**, so no stale vendor price looks like a fact.
- **Money is a decimal string,** one currency per catalog. A model without a price is recorded as unpriced and flagged, never as free.
- **Budgets per tenant and calendar month (UTC),** with a warning share (flag) and a hard limit (block). Over budget is answered with **429, `insufficient_quota`**, and no retry: OpenAI-compatible clients understand it, and a budget isn't a secret.
- **Requests at the same time can overshoot** a little; v0.1 states it. Reservations (hold an estimate, settle afterwards) are designed, not built.
- **Spend store in memory** behind an interface; the worked example is a SQLite store shared by the copies on one machine.
- **Not counted in v0.1:** failed fallback attempts, cloud guardrail and detector calls, and lower prices for cached tokens. Cost-aware routing and forecasting are designed; their code is v0.2.

### Pipeline configuration

**v0.1 config (only the 4 core layers):**

```yaml
pipeline:
  pre:     [gateway.admit, finops.budget_check, sanitization, guardrails.input]
  call:    gateway         # providers: mock (default) | openai | groq | anthropic | gemini
  post:    [guardrails.output, sanitization.detokenize]
  finally: [finops.meter, audit]   # runs on every path: allowed, blocked, or error
  on_block: { status: 403, message_template: "policy_violation" }
```

**Target config (once planned layers exist):**

```yaml
pipeline:
  pre:     [gateway.admit, validation, policy, finops.budget_check, sanitization, guardrails.input]
  call:    gateway
  post:    [guardrails.output, sanitization.detokenize, validation.output]
  finally: [finops.meter, observability, audit]
  on_block: { status: 403, message_template: "policy_violation" }
```

### Runs without an API key

- A **mock provider** (`providers/mock/`) is the default for demos and tests. It returns predictable replies, including ones that contain fake PII, unsafe content, and altered tokens, so every layer has something to act on. It also supports streaming, so streaming paths are tested offline.
- Hosted providers are optional and need a key in the environment (see `.env.example`; no real keys in the repo). See "Model providers" below.

### Model providers

Five providers: the mock, and four hosted ones in one package, `providers/hosted/`. The hosted package uses `httpx` only (ADR-0003), without vendor SDKs, so there are no hidden retries. Facts about vendors were checked on 2026-11-24, and again on 2026-11-25, when the adapters were built.

| Provider | API | Why |
|---|---|---|
| **Mock** | Existing `providers/mock/` | Offline, no key. Never a fallback for a real model: it would give users fake replies |
| **OpenAI** | Chat Completions, with `store: false` | Responses is recommended for new projects, but stores data by default; Chat Completions is still supported |
| **Groq** | Chat Completions, same adapter as OpenAI | Compatible, apart from a few fields it rejects |
| **Anthropic** | Messages | Anthropic doesn't consider its OpenAI-compatible API production-ready for most uses, and it leaves the refusal field empty |
| **Gemini** | `generateContent` | Stateless and still supported. The OpenAI-compatible API is in beta, and Interactions stores requests by default |

**Package layout:**

```
providers/hosted/src/eap_provider_hosted/
├── http.py           # Shared: errors to kinds, streaming, no redirects, no retries
├── openai_chat.py    # OpenAI and Groq
├── anthropic.py
├── gemini.py
└── config.py         # load_providers()
```

**Configuration is in three places:**

1. **Keys** in the environment, such as a local `.env`. Never in YAML.
2. **Models** in `providers.yaml`:

   ```yaml
   providers:
     groq-light:         { kind: groq,      model: openai/gpt-oss-20b,    max_output_tokens: 2048 }
     gemini-light:       { kind: gemini,    model: gemini-3.5-flash-lite, max_output_tokens: 2048 }
     openai-light:       { kind: openai,    model: gpt-6-luna,            max_output_tokens: 2048 }
     openai-standard:    { kind: openai,    model: gpt-6.2-sol,           max_output_tokens: 4096 }
     anthropic-standard: { kind: anthropic, model: claude-sonnet-5-5,     max_output_tokens: 4096 }
     anthropic-frontier: { kind: anthropic, model: claude-opus-5-5,       max_output_tokens: 8192 }
   ```

3. **Routes, zones, and tenants** in `gateway.yaml`, in the same format as today. The same names link the two files, and the gateway checks them at startup:

   ```yaml
   gateway:
     default_route: chat-light
     targets:
       groq-light:   { zone: vendor-groq,   timeout_ms: 5000 }
       gemini-light: { zone: vendor-gemini, timeout_ms: 8000 }
     routes:
       chat-light: { targets: [groq-light, gemini-light], zones: [vendor-groq, vendor-gemini], tenants: ["*"] }
   ```

**Rules:**

- **`kind` fixes the address and the name of the key in code,** so a config change can't send keys or prompts to another address. A missing or empty key is a startup error.
- **The mock is passed in by code,** so the hosted package doesn't depend on it. Other providers can be added the same way.
- **Model IDs are only in config.** The code has no default model.
- **Errors:** can't connect, 5xx, 529, 404 (such as a retired model), and Groq's 498 → `unavailable`; 402 (credit or billing used up) and 429 → `rate_limited`; 401 and 403 → `auth`; other 4xx → `invalid`. An unknown reason for the end of a reply, or an unknown error inside a stream, is `invalid`, too: it may be a refusal.
- **Refusals aren't always errors.** Anthropic sends them as HTTP 200, and Gemini as a block reason, so adapters look inside the reply. A refusal never falls back, although Anthropic suggests retrying on another model.
- **A refusal partway through a stream** ends the request as an error. The user may already have seen some text.
- **One zone per vendor agreement.** Targets of one route must be acceptable for the same data.
- **Text only in v0.1:** no tools or images.

**What vendors may keep** (defaults; contracts can change them):

| Vendor | Default | Note |
|---|---|---|
| OpenAI | Abuse monitoring logs, up to 30 days, also with `store: false`; prompt caches, up to 24 hours | Zero retention needs approval |
| Groq | Nothing, except reliability and abuse logs, up to 30 days | Every customer can turn on zero retention |
| Anthropic | Inputs and outputs, deleted within 30 days; flagged content up to 2 years | Zero retention needs an agreement. Some models, such as Fable 5.2, need 30-day retention and refuse requests without it |
| Gemini | Paid tier: logs for a limited time, only to find misuse; not used to improve products | **Paid tier only.** On the free tier, Google uses prompts to improve its products, and people may read them |

**Tests** run offline against fake servers. A separate, optional `uv run --env-file .env tasks.py live` sends one synthetic prompt to each provider that has a key.

---

## 7. Milestones: 3-Week Plan to v0.1

**Assumptions:**
- 15 working days (Monday–Friday), about 4–6 focused hours a day.
- This schedule is **tight**. If Week 1 runs more than a day over, switch to a **4-week plan**: give each core layer's code a second day, and move the launch to Day 20.
- Weekends are **optional buffer** to catch up if a day slips, not planned work.
- One milestone a day, with a short review at the end of each week.

**v0.1 scope:** foundation + 4 core layers in depth (AI Gateway, Sanitization & Tokenization, Guardrails, FinOps) + other layers as placeholders + 1 reference solution + governance mapping + small benchmarks.

### Week 1: Foundation + first layer design

| Day | Milestone | What you deliver |
|---|---|---|
| 1 | Repo foundation | Repo, folder structure, README skeleton (with audience and "why this repo"), CONTRIBUTING, SECURITY.md, layer template, **`scripts/new_layer.py` generator**, **package naming** (`eap_*`) in the `uv` workspace |
| 2 | Architecture core | `overview.md`, `principles.md`, `reference-flow.md`, `deployment-patterns.md` (**1–2 pages each**), main architecture diagram |
| 3 | Decisions + shared interfaces | ADR-0001 (repo structure + package naming), ADR-0002 (shared interface: **async, decision precedence, fail modes, timeouts, `finally` stage, semver**), ADR-0003 (tech stack), ADR-0004 (streaming); `contracts/` including streaming hooks |
| 4 | Pipeline skeleton + mock provider + CI | Pipeline driven by YAML config (with **timeout/fail-mode wrapper** and **`finally` stage**), streaming mock provider, **minimal audit step** (JSON lines, in `finally`), `tasks.py` (`uv run tasks.py demo` / `test`), reference CI, started by hand (lint + types + tests + link check), pre-commit with gitleaks |
| 5 | Sanitization & Tokenization (design + datasets) + weekly review | `README.md`, `design.md` (including the tokenization decisions in Section 6), `extension-points.md`, `checklist.md`; **threat notes** for the vault and tokenization (for the Day 14 threat model); **build the synthetic PII set and pick a public PII dataset sample** (checked for no real personal data); review week 1 |

**✅ End of week 1:** foundation, shared interfaces (with streaming), and a pipeline that runs offline are in place; the first layer's design is complete.

### Week 2: Core layers

| Day | Milestone | What you deliver |
|---|---|---|
| 6 | Sanitization & Tokenization (code + benchmark) | Regex detector, mask/redact/tokenize strategies, in-memory vault, streaming-safe detokenize, **altered-token test**, a small **custom detector plug-in** as the worked extension example, **detector config file, AWS and Azure stubs**, tests; precision/recall per entity type on **synthetic** data, limitations noted. (Presidio and the public-data benchmark move to Day 12.) |
| 7 | AI Gateway (design) | Design, routing and fallback patterns, streaming flow, deployment options, decision guide; **threat notes** for the gateway (keys, routing, abuse) |
| 8 | AI Gateway (code + benchmark) | Routes with ordered fallback (including one route per **model tier**: light, standard, frontier), **admission check** (`gateway.admit`: tenant access and request limit), minimal OpenAI-compatible endpoint, router hook, streaming, tests; latency added by the gateway; **optional hosted providers** (see "Model providers" in Section 6). Parts below |
| 9 | Guardrails (design + datasets) | Input/output guardrail design, injection-detection patterns (rules → classifier → LLM judge), sliding-window output checks for streams, decision guide; **settings for cloud guardrails** (AWS, Azure, Google Cloud; see "Guardrails design decisions" in Section 6); **threat notes** for guardrail bypasses; **build the attack/safe-prompt set and pick a public prompt-injection dataset sample** |
| 10 | Guardrails (code + benchmark) + weekly review | Rule-based injection detector, output schema check, a **classifier extension point** (interface + stub), **stubs with config examples for the AWS, Azure, and Google Cloud guardrails**, tests; detection rate and false-positive rate on **synthetic + public** data, limitations noted; review week 2 |

**Day 8 in parts.** 8C and 8D replace the one optional adapter of the first plan and add about a day, so they use the weekend buffer.

| Part | What you deliver |
|---|---|
| 8A | Routes, fallback, admission check, router hook, model tiers |
| 8B | HTTP endpoint with hashed API keys, latency benchmark, and a `finish_reason` in the contracts, so cut-off replies are visible |
| 8C | Shared HTTP code, OpenAI and Groq adapters, `load_providers` |
| 8D | Anthropic and Gemini adapters, live check, data-handling table in the docs |

**✅ End of week 2:** 3 core layers complete (design + runnable reference code + measured numbers).

### Week 3: FinOps + reference solution + launch

| Day | Milestone | What you deliver |
|---|---|---|
| 11 | FinOps (design + minimal code) | Metering, pricing catalog, allocation, budgets, cost-aware routing design; **token meter (in `finally`) + budget check step**, tests. Forecasting and cost-aware routing code are **the first items to move to v0.2 if behind**; the meter and budget check stay. |
| 12 | Presidio adapter + placeholder layers | **Presidio adapter** (optional extra) behind the sanitization interface; sanitization benchmark on **public** data, **regex vs. Presidio** side by side; 1-page README + interface stub for each remaining layer, **generated with `scripts/new_layer.py`**, marked "Planned" |
| 13 | Reference solution | `solutions/regulated-chatbot/`: architecture, sequence diagram, runnable offline demo combining the 4 core layers (including one blocked request, to show the `finally` stage); latency per layer measured and added to `benchmarks/`; **record a terminal demo (GIF or asciinema)** |
| 14 | Governance + threat model | OWASP LLM Top 10 → layer → control matrix (OWASP now also lists a 2026 edition: choose the edition first); short NIST AI RMF mapping; **platform threat model** (the gateway and vault as targets), assembled from the threat notes collected on Days 5, 7, and 9; disclaimer |
| 15 | License + README polish + launch v0.1.0 | **Choose and add the license** (`LICENSE`, plus `NOTICE` if Apache-2.0, and a license line in the README footer); README with **demo, diagram, and benchmark table at the top**, a **"Start here" by role** section (architects, engineers, security, risk and compliance), plus the maturity table; diagrams and links checked; `uv run tasks.py demo` tested from a clean clone with no API key (under 5 minutes; on Windows and on Linux via CI, started by hand), tag the release, publish the docs site (optional), launch post (LinkedIn/blog) |

**✅ End of week 3:** a public v0.1 that you can show people.

### If you fall behind

Cut in this order, so the launch date holds:
1. Docs site (keep GitHub-rendered markdown only).
2. NIST AI RMF mapping (keep OWASP LLM Top 10).
3. FinOps forecasting and cost-aware routing code (keep the design, the meter, and the budget check).
4. The hosted providers: Gemini first, then the others (keep the mock provider).
5. The Presidio adapter and the regex vs. Presidio comparison (keep the custom detector plug-in; say in the README that Presidio comes in v0.2).
6. The public-dataset benchmarks (keep the synthetic ones, and say in the README that public results come in v0.2).
7. Placeholder layers reduced to a single table in the root README.

Never cut: shared interfaces (with the runtime rules), the running pipeline, the mock provider, the minimal audit step, the reference solution demo, the custom detector plug-in, or at least one measured number per completed layer with its limitations stated.

---

## 8. Post-v0.1 Roadmap

**Changed after v0.1 (decided 2026-12-11):** v0.2 is narrowed to what closes gaps the threat model and the OWASP mapping point to, and the Agent / Tool Gateway's design, with MCP, moves up from v0.4. The cloud adapters move to v0.3: making them work means real calls to AWS, Azure, and Google Cloud, with accounts, credentials, and paid usage, which the owner decides on. "Community contributions" is dropped, because pull requests aren't accepted.

**Changed after v0.2 (decided 2026-12-26):** v0.3 held more than a week's work, so it gets two weeks, like v0.2, and is narrowed to the agent work, Validation, the Policy Engine, and FinOps' forecasting and reservations. Cost-aware routing moves to v0.4, as it needs the Policy Engine and real prices to mean much; so do the write-ahead audit record and write-once checkpoint stores. The cloud adapters stay stubs and move to v0.4 or later, when the owner chooses to run them.

| Week | Release | Focus |
|---|---|---|
| 4–5 | v0.2 | Observability & Audit in depth, with a tamper-evident audit log replacing the minimal audit step; guardrails classifier plug-in (a small open prompt-injection classifier), benchmarked against the rules; Evaluation as offline regression checks; Agent / Tool Gateway design, with MCP |
| 6–7 | v0.3 | Agent / Tool Gateway code, with a small MCP test server, + 2nd reference solution (an IT helpdesk agent); Validation and the Policy Engine, designed and built; FinOps forecasting and reservations |
| 8 | v0.4 | Switch the reference solution to the target pipeline config; online evals; cost-aware routing; the write-ahead audit record and write-once checkpoint stores; cloud detector and guardrail adapters (AWS, Azure, Google Cloud) if the owner chooses to run them |
| 9+ | v0.5+ | Remaining layers, 3rd reference solution (internal RAG assistant), blog series |

### v0.2 milestones

| Day | Milestone | What you deliver |
|---|---|---|
| 16 | Observability & Audit design | README, design, extension points, checklist: traces, metrics, the tamper-evident audit log, what is never recorded, threat notes, tooling landscape |
| 17 | Observability & Audit code | Hash-chained audit log with signed checkpoints and a `verify` command, replacing the minimal audit step in the reference solution; spans per layer with OpenTelemetry export as an optional extra; tests that edits, deletions, and reordering are detected; time added measured; demo transcript updated |
| 18 | Guardrails classifier plug-in | A small open classifier as an optional extra, chosen for its license, documented training data, and size; weights downloaded and pinned by hash, not stored; benchmarked against the rules on the same data. If no model passes the checks: the plug-in interface and a design note |
| 19 | Evaluation: design and code | Offline runner that replays the benchmark sets as regression checks, with thresholds fixed before the run; online and model-graded evals designed, not built |
| 20 | Week review and governance update | OWASP coverage, threat model, and NIST evidence updated; README numbers; LOG |
| 21 | Agent / Tool Gateway design, with MCP | Tool allowlists per role and tenant, argument checks against each tool's schema, approval by a person, MCP servers allowlisted and pinned, tool results checked by guardrails, sandbox options, threat notes, tooling landscape |
| 22 | Release v0.2.0 | Clean clone, CI by hand, CHANGELOG, tag commands and release notes for the owner |

### v0.3 milestones

Choices made (2026-12-26): the cloud adapters move to v0.4 or later (1A); the agent solution is an IT helpdesk agent, with synthetic tickets, accounts, and mail (2A); MCP is tested in code with a small MCP server in the repo and the official MCP Python SDK as an optional extra, its version and license checked first (3A).

| Day | Milestone | What you deliver |
|---|---|---|
| 23 | Roadmap and contracts | The v0.3 milestones; the tool-call contract changes, with an ADR: tool calls and their results, tool calls on replies and streams, `tool_call_id`, `tool` as a Guardrails source, shared refusal reasons, and how tool definitions reach the model |
| 24 | Tool Gateway code, part 1 | Registry, allowlists per tenant and role, argument checks against each tool's schema, risk classes, limits, an audit record per call, refusals by code; tests that it fails closed |
| 25 | Tool Gateway code, part 2 | Approval bound to the exact call, no answer meaning no; placeholders in arguments, restored only where listed; pinned MCP servers refused with `server_changed` when they change; the sandbox options that can be tested offline |
| 26 | Agent reference solution | An IT helpdesk agent, offline, with a scripted mock model that calls tools: demo, checked transcript, and a release-gate suite with attacks hidden in tool results |
| 27 | Validation: design and code | Schemas, lengths, and token limits for requests and replies, first in `pre` |
| 28 | Policy Engine: design and code | Rules per tenant, role, and data class, kept outside the code; the engine chosen from a checked tooling landscape |
| 29 | FinOps forecasting and reservations | The month-end forecast with an alert; reservations, so requests at the same time can't overshoot a budget |
| 30 | Review and governance update | Threat model (the Tool Gateway's notes join it), OWASP, NIST, README numbers, LOG |
| 31 | Release v0.3.0 | Clean clone, CI by hand, CHANGELOG, tag commands and release notes for the owner |

---

## 9. How to Keep to the Timeline

- **Time-box:** each core layer gets 1 day for design and 1 day for code (FinOps: 1 day for both). Good enough beats perfect for v0.1.
- **Slim template:** 4 docs + `reference/` per layer; split files out only in later versions.
- **Weekly review:** every Friday, check progress against the plan and use the weekend buffer only if needed.
- **Template first:** write the layer template on Day 1; every later layer is just filling in sections.
- **Decide streaming early:** on Day 3, so contracts don't need rework in Week 2.
- **Tiny code:** 100–300 lines per layer, one main path, a few tests.
- **Small benchmarks:** a few dozen synthetic examples plus a sample of a few hundred from one public dataset per layer are enough for v0.1.
- **Datasets on design days:** build and pick datasets on the design days (Days 5 and 9), so the code days only run benchmarks.
- **Collect threats as you go:** add short threat notes on each design day (Days 5, 7, 9), so Day 14 assembles the threat model instead of starting it from scratch.
- **Keep Day 6 lean:** core sanitization code and the synthetic benchmark only; Presidio and public data wait for Day 12.
- **Generate, don't hand-write:** placeholder layers come from `scripts/new_layer.py`.
- **Mermaid diagrams:** they render on GitHub and are quick to change.
- **Ship on Day 15** (end of week 3) even if it isn't perfect, then release steadily (one layer per week).

---

## 10. Conditions for Success

1. `uv run tasks.py demo` **runs** from a clean clone, **offline, with no API key**, on Windows, macOS, and Linux.
2. Design docs are **opinionated**: decision guides and trade-off tables, not generic descriptions.
3. **Same template** in every layer, so the repo feels like one framework.
4. The README frames the repo as a **reference architecture + extensible framework**, and says who it's for and how it differs from existing tools.
5. **Depth before breadth:** 4 layers done well; the rest clearly marked "Planned".
6. At least **one end-to-end reference solution** shows the layers working together.
7. Every completed layer shows **at least one real measured number**, tested on data the author did not write where possible, with a baseline and stated limitations.
8. At least **one working plug-in adapter** shows that the shared interfaces really allow swapping components.
9. A visitor who only skims sees the **demo, diagram, and benchmark table** without scrolling far.

---

## 11. Risks & How to Avoid Them

| Risk | How to avoid it |
|---|---|
| Looks like a generic "awesome list" | Opinionated decision guides, your own diagrams, trade-off tables, measured numbers |
| Seen as "yet another tool" competing with LiteLLM, NeMo, Presidio | "Why this repo" section; existing tools shown as plug-in options |
| Too abstract to use | Runnable `reference/` skeleton per layer + one runnable reference solution |
| Demo fails without an API key | Mock provider as default; hosted providers optional |
| Vendor APIs, model IDs, or data terms change | Model IDs only in config; adapters tested against fake servers; vendor facts dated and checked again before release |
| Prompts reach a vendor without a suitable agreement | One zone per vendor agreement, checked at startup; paid Gemini only; synthetic prompts in the live check |
| Contracts rework when adding streaming | Streaming decided on Day 3 (ADR-0004) |
| Contracts rework from unclear runtime rules | Async, decision precedence, fail modes, timeouts, and the `finally` stage decided on Day 3 (ADR-0002) |
| Benchmarks seen as self-graded | Public dataset samples, a baseline comparison (regex vs. Presidio), and stated limitations |
| Extensibility claimed but not shown | Custom detector plug-in (always) + Presidio adapter (target) + classifier extension point in guardrails |
| Presidio setup is heavy (large spaCy model download) and slips the schedule | Optional extra only, scheduled late (Day 12), and on the cut list |
| Demo or setup fails on Windows | `tasks.py` with uv instead of a Makefile; CI covers Windows and Linux and is run by hand before each release |
| Pipeline config refers to a layer that doesn't exist yet | Minimal audit step in v0.1; v0.1 config lists only steps that exist |
| Model alters tokens, so detokenizing silently fails | Placeholder instruction, tolerant matcher, flag unrestored tokens, mock replies that test it |
| Imports break because folder names aren't valid packages | `eap_*` package names decided on Day 1 (ADR-0001) |
| The platform itself becomes a target (keys, vault) | Platform threat model in `governance/`; vault keys scoped per tenant |
| Visitors skim past the design docs | Demo recording, diagram, and benchmark table at the top of the README |
| Week 2 code days overloaded | Datasets built on design days; time-boxed benchmarks |
| Too many docs per layer for the time | Slim 4-doc template for v0.1 |
| Many half-finished folders | Maturity badges; finish 4 layers before expanding |
| Governance mapping read as a compliance guarantee | Clear disclaimer (see below) |
| Inaccurate or stale vendor comparisons | Date the tooling landscape; state only public, verifiable facts; keep patterns separate from tool choices |
| Unclear reuse terms | License chosen and added on Day 15, before launch (see "Licensing" in Section 5); no outside contributions accepted before then |
| Leaked secrets or sensitive data | Synthetic data or public datasets checked for no real personal data (see "Data rule"), audit log stores no raw PII, `.env.example` only, gitleaks in pre-commit, `SECURITY.md` |

### Governance disclaimer (to include in `governance/README.md` and the root README)

> The mappings in this repository show how each layer can **support** controls in frameworks such as the OWASP Top 10 for LLM Applications, NIST AI RMF, the EU AI Act, and ISO/IEC 42001. They are **guidance, not a guarantee of compliance**, and are not legal advice. Each organization must assess its own obligations with its compliance and legal teams.

---

## 12. Definition of Done for v0.1

- [x] Root README with a demo transcript excerpt (instead of a recording), main diagram, and benchmark table at the top; vision, audience, "Start here" by role, "why this repo", layer map, maturity table, quickstart
- [x] Architecture overview, principles, reference flow, deployment patterns, main diagram
- [x] ADR-0001 (structure + package naming), ADR-0002 (interface + runtime rules), ADR-0003 (tech stack), ADR-0004 (streaming)
- [x] `contracts/` (async, semver `0.1.0`) with streaming hooks + pipeline (timeouts, fail modes, `finally` stage) + streaming mock provider + minimal audit step (JSON lines, no raw PII) + CI passing on Windows and Linux (run by hand on Day 15C)
- [x] `tasks.py` task runner (`uv run tasks.py demo` / `test` / `bench` / `lint`); no Makefile
- [x] 4 core layers with the template (design + minimal reference code + tests + at least one measured number); FinOps forecasting/routing code may move to v0.2, meter and budget check stay
- [x] Hosted providers (OpenAI, Groq, Anthropic, Gemini) tested offline, with the mock still the default (may move to v0.2)
- [x] Custom detector plug-in working as the worked extension example
- [x] Presidio adapter working as an optional extra, benchmarked against the regex detector (may move to v0.2)
- [x] Altered-token test passing for detokenizing
- [x] Remaining 9 layers with README + interface stub (generated), marked "Planned"
- [x] `solutions/regulated-chatbot/` runs offline with `uv run tasks.py demo` in under 5 minutes, including one blocked request (clean clone on Windows, Day 15C: 58 s with nothing cached)
- [x] `benchmarks/` results table (PII precision/recall, injection detection and false-positive rates, latency per layer) on synthetic + public data, with `DATASETS.md` listing sources, licenses, and why each dataset contains no real personal data
- [x] Governance mapping (OWASP LLM Top 10, NIST AI RMF) with disclaimer, plus platform threat model
- [x] License decided on Day 15: none, all rights reserved, stated in the README's License section; CONTRIBUTING, SECURITY.md
- [ ] Tagged `v0.1.0` release + launch post
