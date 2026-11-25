# 01 · AI Gateway

**Maturity:** ⚪ Planned (routing, fallback, and admission work; the HTTP service and measured latency come next)

> Sends each request to an approved model, with fallback, limits, and one API.

## Problem

Without a gateway, every application holds its own provider key and calls its own choice of model. When that provider has an outage, every application fails. When a key leaks, nobody knows which application leaked it. For example, a support chatbot goes down for two hours with its only provider, while a second, approved provider was available all along.

## How it works

Applications ask for a **route**, such as `chat`. They never name a provider or hold a provider key.

| Step | Example |
|---|---|
| The application asks for a route | `chat` |
| The gateway checks tenant and limits | Tenant `acme` may use `chat`, 12 of 60 requests this minute |
| It tries the route's first target | `primary`: no answer in 8 seconds |
| It tries the next one | `backup`: replies |
| The audit log shows what happened | `provider: backup`, 2 attempts |

## Where it sits in the pipeline

The package provides two pipeline parts and an optional service:

| | `gateway.admit` | `gateway` | HTTP service (optional) |
|---|---|---|---|
| **What it does** | Checks the route, the tenant's access, and the request limit | Calls the model, with fallback | OpenAI-compatible endpoint in front of the pipeline |
| **Stage** | `pre` | `call` (a `ModelCall`, not a layer) | Outside the pipeline |
| **Typical position** | First, before anything that costs money | Between `pre` and `post` | – |
| **When it fails** | `closed`: block | The request ends as `error` | – |
| **Timeout** | 50 ms | Per target; the pipeline's `call_timeout_ms` is the overall limit | – |

## Key decisions

| Decision | Choice | Why | Alternatives |
|---|---|---|---|
| What applications ask for | A route name | Models can change without changing applications | Provider and model names |
| Light, standard, or frontier model | One route per tier; the application chooses | Predictable cost and quality | A small model judges each request |
| Routing | Fixed order of targets per route | Predictable, easy to audit | Cost, latency, or content based |
| When to use the next target | Outages only, never after a refusal | Trying models until one agrees defeats safety | Any error |
| Retries | None on the same target | Retries at several levels multiply load in an outage | Retry with backoff |
| Streaming | Fallback until the first text, none after | Two models' texts must not be mixed | Restart the reply |
| Where a target may be | All targets of a route are in its allowed zones | Fallback must not move data to a place it wasn't approved for | Checked per request |
| Unsupported API parameters | Refuse with 400 | Ignoring `max_tokens` or `tools` silently changes cost or meaning | Ignore |

The reasons and trade-offs are in [design.md](design.md).

## What it can't do

**It can't stop applications that bypass it.** If an application has a provider key, it can skip every layer. Keep keys in the gateway only, and block direct access to providers at the network. See [Limits](checklist.md#risks-and-limits).

## Measured numbers

Not measured yet. The latency the gateway adds, compared with a direct call, comes with the code.

## Use it

```python
from eap_gateway import load_gateway

admit, gateway = load_gateway("gateway.yaml", {"primary": ..., "backup": ...})
pipeline = Pipeline(config, layers=[admit, ...], call=gateway)
```

See it run with `uv run tasks.py demo`. An example with three model tiers is in [reference/examples/](reference/examples/).

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | Components, data flow, model tiers, fallback and streaming rules, HTTP API, patterns and trade-offs, deployment options, decision guide, threat notes, tooling landscape |
| [extension-points.md](extension-points.md) | How to plug in your own provider, router, or rate limiter, with one worked example |
| [checklist.md](checklist.md) | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| [reference/](reference/) | Code, config, examples, and tests. The HTTP service comes next |

## Status and roadmap

- **Now:** routes and ordered fallback, whole and streamed replies, the admission check with an in-memory limit, and the router plug-in work in the pipeline.
- **Next, for v0.1:** the HTTP service and measured latency. A real provider adapter is optional.
- **Later:** circuit breaker, weighted and cost-aware routing (with FinOps), shared limits across instances.
