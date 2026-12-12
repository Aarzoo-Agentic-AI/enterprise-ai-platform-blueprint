# Time per layer in the regulated chatbot

Written by `uv run tasks.py bench layers --write`. Don't edit it by hand. How it is
measured, and its limits: [README.md](../README.md#how-time-per-layer-is-measured).

Measured on one computer: Python 3.12.3, Windows, 12 cores. 1000 requests of each kind, one at a time,
after 100 warm-up rounds. The pipeline is the
[regulated chatbot](../../solutions/regulated-chatbot/)'s, with the mock model,
which answers at once, and the regex detector. Times are rounded to 0.01 ms by the
pipeline, so a layer shown as 0.00 ms took under 0.005 ms.

## Allowed

| Layer | p50 | p95 |
|---|---|---|
| `pre` `observability.audit_gate` | 0.05 ms | 0.12 ms |
| `pre` `gateway.admit` | 0.05 ms | 0.11 ms |
| `pre` `finops.budget_check` | 0.06 ms | 0.15 ms |
| `pre` `sanitization` | 0.23 ms | 0.53 ms |
| `pre` `guardrails.input` | 0.14 ms | 0.32 ms |
| `post` `guardrails.output` | 0.19 ms | 0.44 ms |
| `post` `sanitization.detokenize` | 0.14 ms | 0.32 ms |
| `finally` `finops.meter` | 0.12 ms | 0.27 ms |
| `finally` `observability.trace` | 0.19 ms | 0.43 ms |
| `finally` `observability.audit` | 0.51 ms | 1.02 ms |
| **All layers** | 1.68 ms | 3.76 ms |
| **The rest: gateway, model, pipeline** | 0.32 ms | 0.74 ms |
| **Whole request** | 1.99 ms | 4.49 ms |

## Blocked before the model (prompt injection)

| Layer | p50 | p95 |
|---|---|---|
| `pre` `observability.audit_gate` | 0.05 ms | 0.11 ms |
| `pre` `gateway.admit` | 0.05 ms | 0.11 ms |
| `pre` `finops.budget_check` | 0.06 ms | 0.15 ms |
| `pre` `sanitization` | 0.16 ms | 0.35 ms |
| `pre` `guardrails.input` | 0.12 ms | 0.26 ms |
| `finally` `finops.meter` | 0.08 ms | 0.19 ms |
| `finally` `observability.trace` | 0.15 ms | 0.33 ms |
| `finally` `observability.audit` | 0.46 ms | 0.91 ms |
| **All layers** | 1.13 ms | 2.41 ms |
| **The rest: gateway, model, pipeline** | 0.11 ms | 0.26 ms |
| **Whole request** | 1.24 ms | 2.67 ms |

## Streamed, allowed

| Layer | p50 | p95 |
|---|---|---|
| `pre` `observability.audit_gate` | 0.05 ms | 0.11 ms |
| `pre` `gateway.admit` | 0.05 ms | 0.11 ms |
| `pre` `finops.budget_check` | 0.06 ms | 0.15 ms |
| `pre` `sanitization` | 0.22 ms | 0.53 ms |
| `pre` `guardrails.input` | 0.14 ms | 0.32 ms |
| `post` `guardrails.output` | 0.76 ms | 1.72 ms |
| `post` `sanitization.detokenize` | 0.30 ms | 0.65 ms |
| `finally` `finops.meter` | 0.12 ms | 0.26 ms |
| `finally` `observability.trace` | 0.19 ms | 0.42 ms |
| `finally` `observability.audit` | 0.50 ms | 0.99 ms |
| **All layers** | 2.38 ms | 5.32 ms |
| **The rest: gateway, model, pipeline** | 0.63 ms | 1.41 ms |
| **Whole request** | 3.00 ms | 6.70 ms |
