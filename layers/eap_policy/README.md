# 05 · Policy Engine

**Maturity:** ⚪ Planned

> Decides per tenant, role, and data class what a request may do, from rules kept outside the code.

## Problem

Without it, rules such as "the HR team may use the frontier model" or "health data never goes to a cloud model" end up as `if` statements spread over the layers. Nobody can review them in one place, and changing one means a release.

## Where it sits

| | |
|---|---|
| **Stage** | `pre` |
| **Typical position** | After `gateway.admit` and `validation`, before the budget check |
| **Default fail mode** | `closed`: without a decision, the request isn't known to be allowed |
| **Default timeout** | 50 ms |

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| Rule language | OPA (Rego), Cedar, plain YAML rules |
| Where rules are evaluated | In the process; a policy service next to it |
| What the rules can read | Tenant, role, route, data classes found by Sanitization; never the raw text |
| How rule changes are reviewed | Pull requests with tests; a policy admin UI |

## Related layers

- [AI Gateway](../eap_gateway/) admission checks tenant access and request limits today; the Policy Engine would take over the access rules.
- [Identity & Access](../eap_identity/) supplies the principal and roles the rules read.
- [Sanitization](../eap_sanitization/) findings could feed data-class rules, such as no cloud model for health data.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub and a test, so the layer has a place in the code and its interface can be discussed. It isn't in any pipeline config.
- **Next:** design and code in v0.3, with Validation.
