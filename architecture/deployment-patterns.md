# Deployment Patterns

The same pipeline and layers can be deployed in different places. This page compares the four common patterns and helps you choose. The layers don't change between patterns; only where the pipeline runs does.

## The patterns

```mermaid
flowchart TB
    subgraph A["1. Library, in-process"]
        A1["Application + pipeline"] --> A2["Model provider"]
    end
    subgraph B["2. Sidecar"]
        B1["Application"] --> B2["Pipeline sidecar"] --> B3["Model provider"]
    end
    subgraph C["3. Central gateway"]
        C1["App 1"] --> C4["Pipeline service"]
        C2["App 2"] --> C4
        C3["App 3"] --> C4
        C4 --> C5["Model providers"]
    end
    subgraph D["4. Service mesh"]
        D1["Application"] --> D2["Mesh proxy"] --> D4["Model provider"]
        D2 <--> D3["Pipeline as external processor"]
    end
```

| | 1. Library | 2. Sidecar | 3. Central gateway | 4. Service mesh |
|---|---|---|---|---|
| **How it works** | The app imports the pipeline and calls it directly | The pipeline runs next to each app instance, e.g. as a second container | All apps call one shared pipeline service | The mesh proxy (e.g. Envoy) hands each AI request to the pipeline before forwarding it |
| **Added latency** | Lowest (no network hop) | Low (local hop) | Medium (one network hop) | Low to medium |
| **Central control** | Weak: each app can skip or misconfigure it | Medium: platform owns the sidecar image | Strong: one place for policy, keys, budgets, audit | Strong: enforced by the mesh |
| **Can apps bypass it?** | Yes | Possible | Not if provider keys live only in the gateway | Not if network policy forces traffic through the mesh |
| **Language support** | Python apps only (for this reference code) | Any language | Any language | Any language |
| **Shared state** (vault, budgets) | Must be external to share across instances | Must be external | Natural: the service owns it | Must be external |
| **Operational effort** | Lowest | Medium | Medium: run and scale one critical service | Highest: needs a mesh already in place |
| **Main risk** | Inconsistent use across teams | Many copies to keep updated | Single point of failure and bottleneck | Complexity |

## Decision guide

- **Choose the central gateway** when many teams or applications use AI, you need one place for keys, policies, budgets, and audit, and a small added latency is acceptable. **This is the default recommendation for most enterprises.**
- **Choose the library** for a single application, for latency-critical paths, or for prototypes. Accept that enforcement depends on each team.
- **Choose a sidecar** when apps are in several languages, you run on Kubernetes, and you want per-app isolation without a shared bottleneck.
- **Choose the service mesh** only if you already run a mesh and want enforcement at the network level that apps can't avoid.
- **Combine patterns** when needs differ: a central gateway for most traffic, and the library for one latency-critical service, both using the same pipeline config and shared state.

## Things that apply to every pattern

- **Keep provider keys away from applications.** If apps hold model API keys, they can call providers directly and skip the pipeline. Keys belong to the gateway, sidecar, or mesh.
- **Shared state must be shared.** With more than one pipeline instance, the token vault, budgets, and audit log need an external store. In-memory state (v0.1) only works for one instance.
- **Plan for the pipeline being down.** Decide per tenant whether AI features fail closed (unavailable) or degrade, and make the gateway highly available if it's central.
- **Keep the gateway itself in the threat model.** A central pipeline holds keys, the vault, and every prompt: it's a high-value target (see [governance/](../governance/)).

## In this repo

v0.1 runs the pipeline as a **library**, and the AI Gateway layer can also run as a small **FastAPI service** (an OpenAI-compatible endpoint), which is the central-gateway pattern in miniature. Sidecar and service-mesh deployments are documented here, not built.
