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
| `pre` `gateway.admit` | 0.09 ms | 0.22 ms |
| `pre` `finops.budget_check` | 0.10 ms | 0.27 ms |
| `pre` `sanitization` | 0.35 ms | 0.88 ms |
| `pre` `guardrails.input` | 0.20 ms | 0.52 ms |
| `post` `guardrails.output` | 0.28 ms | 0.72 ms |
| `post` `sanitization.detokenize` | 0.21 ms | 0.55 ms |
| `finally` `finops.meter` | 0.18 ms | 0.44 ms |
| `finally` `audit` | 1.14 ms | 2.52 ms |
| **All layers** | 2.55 ms | 5.99 ms |
| **The rest: gateway, model, pipeline** | 0.48 ms | 1.21 ms |
| **Whole request** | 3.03 ms | 7.30 ms |

## Blocked before the model (prompt injection)

| Layer | p50 | p95 |
|---|---|---|
| `pre` `gateway.admit` | 0.08 ms | 0.22 ms |
| `pre` `finops.budget_check` | 0.10 ms | 0.26 ms |
| `pre` `sanitization` | 0.24 ms | 0.61 ms |
| `pre` `guardrails.input` | 0.17 ms | 0.44 ms |
| `finally` `finops.meter` | 0.13 ms | 0.33 ms |
| `finally` `audit` | 1.07 ms | 2.37 ms |
| **All layers** | 1.80 ms | 4.27 ms |
| **The rest: gateway, model, pipeline** | 0.17 ms | 0.42 ms |
| **Whole request** | 1.96 ms | 4.69 ms |

## Streamed, allowed

| Layer | p50 | p95 |
|---|---|---|
| `pre` `gateway.admit` | 0.08 ms | 0.22 ms |
| `pre` `finops.budget_check` | 0.10 ms | 0.26 ms |
| `pre` `sanitization` | 0.34 ms | 0.87 ms |
| `pre` `guardrails.input` | 0.20 ms | 0.52 ms |
| `post` `guardrails.output` | 1.18 ms | 2.94 ms |
| `post` `sanitization.detokenize` | 0.43 ms | 1.08 ms |
| `finally` `finops.meter` | 0.18 ms | 0.47 ms |
| `finally` `audit` | 1.14 ms | 2.52 ms |
| **All layers** | 3.67 ms | 8.83 ms |
| **The rest: gateway, model, pipeline** | 1.01 ms | 2.52 ms |
| **Whole request** | 4.69 ms | 11.31 ms |
