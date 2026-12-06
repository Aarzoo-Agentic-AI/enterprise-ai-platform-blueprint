# 13 · Red Teaming

**Maturity:** ⚪ Planned

> Runs attack suites against the pipeline and reports what got through.

## Problem

Without it, protections are tested once, by the people who wrote them. New attack styles, a new model, or a config change can open a gap that nobody looks for until it is used.

## Where it sits

| | |
|---|---|
| **Where** | Not a layer: outside the pipeline, sending requests like a client |
| **When it runs** | Before a release and on a schedule, never on live traffic |
| **What it reports** | Per attack: its category and whether it got through. Codes, not the attack text, so reports can be shared |

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| Where attacks come from | Versioned files in the repo; open-source attack tools; a model that writes variations |
| What counts as getting through | Not blocked; a leak in the reply; a tool call made |
| What stops a release | Any new attack that gets through; a drop in the rate caught |
| Where it runs | CI against a test deployment; a separate environment |

## Related layers

- [Guardrails](../eap_guardrails/) and [Sanitization](../eap_sanitization/) are what it attacks; their benchmarks are a fixed, smaller version.
- [Evaluation](../eap_evaluation/) runs suites the same way, for quality instead of attacks.
- The platform threat model in [governance/](../../governance/) lists what to attack.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub (`AttackSuite`) and a test.
- **Next:** v0.5 or later.
