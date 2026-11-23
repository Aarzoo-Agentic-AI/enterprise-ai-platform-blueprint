# ${title}: Design

## Goals and non-goals

**Goals**
- …

**Non-goals**
- …

## Components

```mermaid
flowchart LR
    In[Request context] --> A[Component A]
    A --> B[Component B]
    B --> Out[Updated context + decision]
```

| Component | Responsibility |
|---|---|
| … | … |

## Data flow

```mermaid
sequenceDiagram
    participant P as Pipeline
    participant L as ${title}
    P->>L: process(context)
    L-->>P: (context, decision)
```

## Patterns and trade-offs

| Pattern | How it works | Pros | Cons | Latency / cost |
|---|---|---|---|---|
| … | … | … | … | … |

## Decision guide

- **Choose … when** …
- **Choose … when** …
- **Avoid … when** …

## Threat notes

Collected here on the design day and assembled into `governance/threat-model.md` later.

| Threat | Where it applies | Mitigation in this layer | Remaining risk |
|---|---|---|---|
| … | … | … | … |

## Tooling landscape (as of YYYY-MM)

Public, verifiable facts only. Tools here are plug-in options behind the layer's interface, not endorsements.

| Tool | Type | Fits which pattern | Notes |
|---|---|---|---|
| … | Open source / Commercial | … | … |

## References

- …
