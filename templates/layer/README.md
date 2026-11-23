# ${number} · ${title}

**Maturity:** ${maturity_badge}

> ${summary}

## Problem

What goes wrong without this layer, in 2–4 sentences. Name a concrete failure, for example a leaked customer record or a runaway cost.

## Where it sits in the pipeline

| | |
|---|---|
| **Stage** | `pre` / `post` / `finally` (one layer per stage; a package can provide several) |
| **Typical position** | After … , before … (the pipeline config sets the actual order) |
| **Default fail mode** | `open` / `closed`, and why |
| **Default timeout** | … ms |

## Key decisions

| Decision | Choice | Why | Alternatives |
|---|---|---|---|
| … | … | … | See [design.md](design.md) |

## Measured numbers

| Metric | Dataset | Result | Baseline | Limitations |
|---|---|---|---|---|
| … | … | … | … | … |

## In this folder

${files_table}

## Status and roadmap

- **Now:** …
- **Next:** …
