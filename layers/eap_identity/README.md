# 11 · Identity & Access

**Maturity:** ⚪ Planned

> Turns a sign-in, API key, or service account into the principal every layer reads.

## Problem

Without it, each application decides who its users are, and the platform trusts whatever it is told. Per-tenant limits, budgets, and audit records are only as good as that identity.

## Where it sits

| | |
|---|---|
| **Where** | Not a layer: at the edge, before the pipeline. Its result is `Context.principal` |
| **Why there** | Every layer reads the principal, so it must exist before the first one runs, and text in the request can never change it |
| **When it fails** | Refuse the request (HTTP 401) |
| **Today** | The AI Gateway's HTTP service checks hashed API keys and sets the principal |

## Decisions to make

To be settled in the design. The options are a starting list, not a choice.

| Decision | Options |
|---|---|
| Sign-in for people | OIDC tokens from the company's identity provider |
| Sign-in for services | Workload identity; API keys with rotation |
| How groups become roles | A mapping in config; claims in the token |
| Whose identity reaches tools | The user's; the agent's own; both |

## Related layers

- [AI Gateway](../eap_gateway/) has the API keys today.
- [Policy Engine](../eap_policy/) reads the roles.
- [Agent / Tool Gateway](../eap_tool_gateway/) acts on someone's behalf, so it needs to know whose.

## In this folder

| File | What's in it |
|---|---|
| [reference/](reference/) | Interface stub only; design docs come later |

## Status and roadmap

- **Now:** an interface stub (`Authenticator`, with an OIDC stub) and a test.
- **Next:** v0.5 or later.
