# 04 · Guardrails

**Maturity:** 🟢 Reference

> Checks prompts for injection and jailbreaks, and replies for unsafe content and leaks.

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

| File | What's in it |
|---|---|
| [design.md](design.md) | Components, data flow, patterns and trade-offs, decision guide, threat notes, tooling landscape |
| [extension-points.md](extension-points.md) | Where and how to plug in your own components, with one worked example |
| [checklist.md](checklist.md) | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| [reference/](reference/) | Interface and minimal runnable skeleton, tests |

## Status and roadmap

- **Now:** …
- **Next:** …
