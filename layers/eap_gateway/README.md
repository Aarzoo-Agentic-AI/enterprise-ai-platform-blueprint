# 01 · AI Gateway

**Maturity:** 🟢 Reference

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

The reasons and trade-offs are in [design.md](design.md). How this compares with the gateways of AWS and Azure: [Compared with cloud gateways](design.md#compared-with-cloud-gateways).

## What it can't do

**It can't stop applications that bypass it.** If an application has a provider key, it can skip every layer. Keep keys in the gateway only, and block direct access to providers at the network. See [Limits](checklist.md#risks-and-limits).

## Measured numbers

Time added, with a mock model that answers at once ([details](../../benchmarks/results/gateway.md)):

| Where | Compared with | p50 | p95 |
|---|---|---|---|
| Gateway in the library | A direct call | 0.09 ms | 0.17 ms |
| Admission and gateway in the pipeline | A pipeline without them | 0.19 ms | 0.36 ms |
| HTTP service, whole reply | An HTTP round trip without any work | 1.30 ms | 1.81 ms |
| The same, with the round trip | The pipeline without HTTP | 6.72 ms | 9.19 ms |

One computer, one request at a time, no network, so this shows the order of magnitude, not what a deployment will see. In an outage, waiting for the first model costs far more than the gateway: up to the target's `timeout_ms`.

## Use it

```python
from eap_gateway import load_gateway

admit, gateway = load_gateway("gateway.yaml", {"primary": ..., "backup": ...})
pipeline = Pipeline(config, layers=[admit, ...], call=gateway)
```

See it run with `uv run tasks.py demo`. An example with three model tiers is in [reference/examples/](reference/examples/).

**As a service,** with the `service` extra:

```python
from eap_gateway import load_config
from eap_gateway.keys import load_keys
from eap_gateway.service import create_app

app = create_app(pipeline, load_config("gateway.yaml"), load_keys("keys.yaml"))
```

Run `app` with any ASGI server, behind a TLS proxy. Make a key with `python -m eap_gateway.keys`. To try it on your machine, run `uv run tasks.py serve`, then `uv run tasks.py ask` in a second terminal.

## In this folder

| File | What's in it |
|---|---|
| [design.md](design.md) | Components, data flow, model tiers, fallback and streaming rules, HTTP API, patterns and trade-offs, deployment options, decision guide, comparison with cloud gateways, threat notes, tooling landscape |
| [extension-points.md](extension-points.md) | How to plug in your own provider, router, rate limiter, or key store, with one worked example |
| [checklist.md](checklist.md) | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| [reference/](reference/) | Code, config, examples, and tests |

## Status and roadmap

- **Now:** routes and ordered fallback, whole and streamed replies, the admission check with an in-memory limit, and the router plug-in work in the pipeline. The HTTP service works with API keys, and the added time is measured. OpenAI, Groq, Anthropic, and Gemini are optional [hosted providers](../../providers/README.md#hosted), tested offline, with a check against the real services that you run with your own keys.
- **Next:** run that check once against the real services. It hasn't been run yet.
- **Later:** circuit breaker, weighted and cost-aware routing (with FinOps), shared limits across instances.
