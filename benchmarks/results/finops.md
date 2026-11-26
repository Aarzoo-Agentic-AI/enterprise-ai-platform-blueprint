# FinOps: costs checked, and time added

Written by `uv run tasks.py bench finops --write`. Don't edit it by hand. How it is
measured, and its limits: [README.md](../README.md#how-finops-is-measured).

## Costs against prices worked out by hand

Each request goes through the real pipeline; the cost is read from its audit record.
Prices per million tokens: `mock-1` 0.50 in, 1.50 out; `example-large` 3.00 in,
15.00 out. Example values, not any vendor's.

| Request | Model | Tokens in / out | By hand (per million) | Expected | Audit record | Same |
|---|---|---|---|---|---|---|
| A short chat request | `mock-1` | 56 / 11 | 56 × 0.50 + 11 × 1.50 = 44.50 | 0.0000445 | 0.0000445 | yes |
| One input token | `mock-1` | 1 / 0 | 1 × 0.50 = 0.50 | 0.0000005 | 0.0000005 | yes |
| One output token | `mock-1` | 0 / 1 | 1 × 1.50 = 1.50 | 0.0000015 | 0.0000015 | yes |
| A million tokens of each | `mock-1` | 1,000,000 / 1,000,000 | 1,000,000 × 0.50 + 1,000,000 × 1.50 = 2,000,000 | 2 | 2 | yes |
| A larger model | `example-large` | 1,200 / 350 | 1,200 × 3.00 + 350 × 15.00 = 8,850 | 0.00885 | 0.00885 | yes |
| A long document on the larger model | `example-large` | 128,000 / 4,096 | 128,000 × 3.00 + 4,096 × 15.00 = 445,440 | 0.44544 | 0.44544 | yes |
| A model without a price | `other-1` | 10 / 10 | no price: flagged, not 0 | null, unpriced | null, unpriced | yes |
| Blocked before the model | `mock-1` | 56 / 11 | no model call | 0 | 0 | yes |
| A reply blocked after the model | `mock-1` | 20 / 30 | 20 × 0.50 + 30 × 1.50 = 55 | 0.000055 | 0.000055 | yes |

## A month of small requests

| Requests | Expected | Spend store | Same | Adding floats instead |
|---|---|---|---|---|
| 10,000 × 0.0000445 | 0.445 | 0.445 | yes | 0.4450000000000264 |

## A budget, one request at a time

Budget 0.0002, warning from 0.8 of it (0.00016); each request costs 0.0000445.

| Request | Spent before it | Expected | Budget check | Same |
|---|---|---|---|---|
| 1 | 0 | allow | allow | yes |
| 2 | 0.0000445 | allow | allow | yes |
| 3 | 0.000089 | allow | allow | yes |
| 4 | 0.0001335 | allow | allow | yes |
| 5 | 0.000178 | flag | flag | yes |
| 6 | 0.0002225 | block | block | yes |
| 7 | 0.0002225 | block | block | yes |
| 8 | 0.0002225 | block | block | yes |

## Requests at the same time

20 requests for the tenant with the 0.0002 budget, sent together, with a model
that takes 20 ms. All of them pass the check before the first one is metered.

| Requests | Allowed | Spent after | Budget | Over by |
|---|---|---|---|---|
| 20 | 20 | 0.00089 | 0.0002 | 0.00069 |

## Time added by FinOps

Measured on one computer: Python 3.12.3, Windows, 12 cores. 2000 requests each, one at a time.
The difference between the two medians (p50), and between the two 95th percentiles (p95).

| | Compared with | p50 | p95 |
|---|---|---|---|
| The same with FinOps, spend in memory | Pipeline with admission and gateway | 0.09 ms | 0.61 ms |
| The same with FinOps, spend in SQLite | Pipeline with admission and gateway | 5.73 ms | 10.98 ms |
| HTTP service with FinOps, whole reply | HTTP service, whole reply | 0.21 ms | 0.62 ms |

## In the library

| Measured | p50 | p95 | p99 |
|---|---|---|---|
| Pipeline with admission and gateway | 0.70 ms | 1.71 ms | 2.07 ms |
| The same with FinOps, spend in memory | 0.79 ms | 2.32 ms | 2.93 ms |
| The same with FinOps, spend in SQLite | 6.43 ms | 12.69 ms | 15.36 ms |
| Budget check alone, in memory | 0.10 ms | 0.27 ms | 0.42 ms |
| Meter alone, in memory | 0.06 ms | 0.19 ms | 0.31 ms |
| Budget check alone, SQLite | 0.18 ms | 0.56 ms | 0.74 ms |
| Meter alone, SQLite | 5.11 ms | 11.01 ms | 12.88 ms |

## Over HTTP, on the same machine

| Measured | p50 | p95 | p99 |
|---|---|---|---|
| HTTP service, whole reply | 4.33 ms | 17.31 ms | 22.59 ms |
| HTTP service with FinOps, whole reply | 4.53 ms | 17.94 ms | 24.59 ms |
