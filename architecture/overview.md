# Architecture Overview

The Enterprise AI Platform Blueprint puts a **pipeline of independent layers** between your applications and the model providers they call. Each layer handles one concern, such as personal data, prompt injection, or cost, and all layers follow the same small interface, so you can add, remove, replace, and reorder them through configuration.

## The big picture

```mermaid
flowchart LR
    App["Client applications<br/>chatbots, agents, internal tools"]

    subgraph Pipeline["Pipeline, configured per tenant"]
        Pre["pre<br/>1. Audit: gate<br/>2. Gateway: admit<br/>3. FinOps: budget check<br/>4. Sanitization: tokenize<br/>5. Guardrails: input"]
        Call["call<br/>AI Gateway<br/>routing, fallback, streaming"]
        Post["post<br/>1. Guardrails: output<br/>2. Sanitization: detokenize"]
        Fin["finally, on every path<br/>1. FinOps: meter<br/>2. Observability: trace<br/>3. Audit: chained record"]
        Pre --> Call --> Post --> Fin
        Pre -. "blocked" .-> Fin
    end

    Providers["Model providers<br/>mock (default), hosted APIs, self-hosted"]
    State[("Shared state<br/>tenant config, token vault,<br/>pricing and budgets,<br/>audit log and checkpoints")]
    Traces["Trace backend<br/>OpenTelemetry, optional"]

    App -->|"request"| Pre
    Call <-->|"model call"| Providers
    Post -->|"response"| App
    Pipeline -.- State
    Fin -->|"spans, metrics"| Traces
```

| Shared state | Used by | v0.2 | Production options |
|---|---|---|---|
| Tenant config and policies | Pipeline runner, every layer | YAML files | Config service, policy engine |
| Token vault | Sanitization (tokenize, detokenize) | In memory, per tenant and request (or session) | Redis with KMS envelope encryption, HashiCorp Vault |
| Pricing catalog and budgets | FinOps (budget check, meter) | YAML + in memory | Database, FinOps platform |
| Request limits | AI Gateway (admit) | In memory, per instance | Shared limiter such as Redis |
| Audit log | Observability & Audit | Hash-chained JSON lines in daily files, signed checkpoints in a separate local folder | Checkpoints in write-once storage, a key in a KMS; a copy to a SIEM for search |

This is the **v0.2 pipeline**: the four core layers, with Observability & Audit around them. Later layers (validation, policy, and others) slot into the same stages.

## Building blocks

| Block | What it is | Where |
|---|---|---|
| **Contracts** | The shared interface: `Context`, `Decision`, `Layer`, and streaming hooks | [contracts/](../contracts/) |
| **Pipeline runner** | Runs layers in the configured order and enforces timeouts, fail modes, and the `finally` stage | Built on Day 4 |
| **Layers** | Independent components, one concern each, depending only on the contracts | [layers/](../layers/) |
| **Providers** | Adapters for model providers, including an offline mock | [providers/](../providers/) |
| **Configuration** | YAML that sets which layers run, in what order, per tenant | Built on Day 4 |
| **Reference solutions** | End-to-end scenarios that combine layers; the first is the [regulated chatbot](../solutions/regulated-chatbot/) | [solutions/](../solutions/) |

## Stages

Every request moves through four stages. Each layer declares the stage it belongs to.

| Stage | When it runs | Typical layers | If a layer blocks |
|---|---|---|---|
| `pre` | Before the model is called | Gateway admission, budget check, sanitization, input guardrails, validation, policy | The model is never called; a policy message is returned |
| `call` | The model call itself | AI Gateway (routing, fallback, streaming) | – |
| `post` | After the model replies, before the user sees it | Output guardrails, detokenize, output validation | The reply is withheld; a policy message is returned |
| `finally` | On **every** path: allowed, blocked, or error | FinOps metering, traces and metrics, the audit record | – (these layers record; they don't block) |

The `finally` stage matters because every request needs an audit record, blocked ones most of all, and many blocked requests still cost money: a reply blocked in `post` was already generated, and model-based checks (such as an LLM judge) use tokens even when they block in `pre`.

## How layers interact

Layers never call each other. They communicate only through the **context** that the pipeline passes along:

- Each layer reads the context, may change it, and returns a **decision**: `allow`, `block`, `transform`, or `flag`.
- **Findings** (for example, "2 email addresses tokenized" or "possible injection, score 0.82") build up in the context in order, so later layers and the audit log can see everything that happened.
- The **pipeline runner**, not the layers, applies timeouts and each layer's fail mode (`open` or `closed`).

The exact rules (decision precedence, error handling, streaming) are recorded in [ADR-0002](../adr/0002-shared-interface.md) and [ADR-0004](../adr/0004-streaming.md).

## Layer map

The 13 layers, grouped by the concern they address:

| Concern | Layers |
|---|---|
| **Traffic and access** | 01 AI Gateway · 11 Identity & Access |
| **Data protection** | 03 Sanitization & Tokenization · 02 Validation |
| **Safety and security** | 04 Guardrails · 12 Agent / Tool Gateway · 13 Red Teaming |
| **Governance and control** | 05 Policy Engine · 07 Observability & Audit · 06 Evaluation |
| **Cost and efficiency** | 08 FinOps · 09 Semantic Cache · 10 Prompt Registry |

Most layers run inside the pipeline. Two run alongside it: **Evaluation** (offline test suites and sampled checks of live traffic) and **Red Teaming** (attack suites run against the pipeline).

## "AI Gateway": a layer and a deployment

The name is used in two ways, and it helps to keep them apart:

- **The AI Gateway layer** is the `call` stage: one API in front of many providers, with routing, fallback, and streaming. Its `gateway.admit` part runs first in `pre` and checks access and rate limits. See its [design](../layers/eap_gateway/design.md).
- **A gateway deployment** is running the whole pipeline as a central service that applications call. That's one of several options; see [deployment-patterns.md](deployment-patterns.md).

## v0.2 and the target

"Pipeline" here means the request pipeline, not CI/CD. The code is in [pipeline/](../pipeline/).

```yaml
# v0.2
pipeline:
  pre:     [observability.audit_gate, gateway.admit, finops.budget_check, sanitization, guardrails.input]
  call:    gateway
  post:    [guardrails.output, sanitization.detokenize]
  finally: [finops.meter, observability.trace, observability.audit]

# Target, once the planned layers exist
pipeline:
  pre:     [observability.audit_gate, gateway.admit, validation, policy, finops.budget_check, sanitization, guardrails.input]
  call:    gateway
  post:    [guardrails.output, sanitization.detokenize, validation.output]
  finally: [finops.meter, observability.trace, observability.audit]
```

## Out of scope

- Model training, fine-tuning, and hosting.
- Application logic, such as conversation design or user interfaces.
- Production infrastructure (databases, Kubernetes, high availability). Each layer's `checklist.md` lists what to add; v0.2 keeps state in memory or in local files.

## Read next

- [principles.md](principles.md): the rules every layer follows.
- [reference-flow.md](reference-flow.md): one request's path through every layer, step by step.
- [The regulated chatbot](../solutions/regulated-chatbot/#architecture): this pipeline as a runnable solution, with each layer's settings and its sequence diagrams.
- [deployment-patterns.md](deployment-patterns.md): library, sidecar, central gateway, or service mesh.
