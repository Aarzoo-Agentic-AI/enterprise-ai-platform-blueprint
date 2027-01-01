# Agent / Tool Gateway: time added

Written by `uv run tasks.py bench tools --write`. Don't edit it by hand. How it is
measured, and its limits: [README.md](../README.md#how-the-tool-gateway-is-measured).

Measured on one computer: Python 3.12.3, Windows, 12 cores. 2000 calls each, one at a time.

## Added by the gateway

The difference between the two medians (p50), and between the two 95th percentiles (p95).

| | Compared with | p50 | p95 |
|---|---|---|---|
| Gateway: a read tool | Direct call to the tool | 0.07 ms | 0.12 ms |
| Gateway: a value restored | Direct call to the tool | 0.06 ms | 0.10 ms |
| Gateway: approved by a person | Direct call to the tool | 0.09 ms | 0.14 ms |
| Gateway: a read tool, hash-chained audit record | Direct call to the tool | 0.10 ms | 0.18 ms |
| Gateway: an MCP tool | Direct call to the MCP server | 0.05 ms | 0.06 ms |

## Against the target

The checklist's target: under 5 ms added at p95, without the tool and without waiting for a person.

| Path | p95 added | Under 5 ms |
|---|---|---|
| Gateway: a read tool | 0.12 ms | yes |
| Gateway: a value restored | 0.10 ms | yes |
| Gateway: approved by a person | 0.14 ms | yes |
| Gateway: a read tool, hash-chained audit record | 0.18 ms | yes |
| Gateway: an MCP tool | 0.06 ms | yes |

## Each step

| Measured | p50 | p95 | p99 |
|---|---|---|---|
| Direct call to the tool | 0.00 ms | 0.00 ms | 0.00 ms |
| Gateway: a read tool | 0.07 ms | 0.12 ms | 0.18 ms |
| Gateway: a value restored | 0.06 ms | 0.10 ms | 0.14 ms |
| Gateway: approved by a person | 0.09 ms | 0.14 ms | 0.19 ms |
| Gateway: a read tool, hash-chained audit record | 0.10 ms | 0.18 ms | 0.24 ms |
| Direct call to the MCP server | 0.51 ms | 0.89 ms | 1.22 ms |
| Gateway: an MCP tool | 0.55 ms | 0.94 ms | 1.30 ms |
