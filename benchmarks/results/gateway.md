# AI Gateway: time added

Written by `uv run tasks.py bench gateway --write`. Don't edit it by hand. How it is
measured, and its limits: [README.md](../README.md#how-the-gateway-is-measured).

Measured on one computer: Python 3.12.3, Windows, 12 cores. 2000 requests each, one at a time.

## Added by the gateway

The difference between the two medians (p50), and between the two 95th percentiles (p95).

| | Compared with | p50 | p95 |
|---|---|---|---|
| Gateway | Direct call to the model | 0.09 ms | 0.17 ms |
| Gateway, first text | Direct call, first text | 0.11 ms | 0.21 ms |
| Gateway, first model down | Gateway | 0.03 ms | 0.07 ms |
| Pipeline with admission and gateway | Pipeline without the gateway | 0.19 ms | 0.36 ms |
| HTTP service, whole reply | Pipeline with admission and gateway | 6.72 ms | 9.19 ms |
| HTTP service, whole reply | HTTP round trip without any work (`/health`) | 1.30 ms | 1.81 ms |

## In the library

| Measured | p50 | p95 | p99 |
|---|---|---|---|
| Direct call to the model | 0.02 ms | 0.04 ms | 0.09 ms |
| Gateway | 0.11 ms | 0.21 ms | 0.42 ms |
| Gateway, first model down | 0.14 ms | 0.27 ms | 0.49 ms |
| Direct call, first text | 0.03 ms | 0.06 ms | 0.13 ms |
| Gateway, first text | 0.14 ms | 0.27 ms | 0.52 ms |
| Pipeline without the gateway | 0.18 ms | 0.38 ms | 0.59 ms |
| Pipeline with admission and gateway | 0.37 ms | 0.75 ms | 1.26 ms |

## Over HTTP, on the same machine

| Measured | p50 | p95 | p99 |
|---|---|---|---|
| HTTP round trip without any work (`/health`) | 5.80 ms | 8.12 ms | 10.41 ms |
| HTTP service, whole reply | 7.10 ms | 9.93 ms | 12.19 ms |
| HTTP service, streamed reply to the end | 9.90 ms | 13.93 ms | 18.07 ms |
