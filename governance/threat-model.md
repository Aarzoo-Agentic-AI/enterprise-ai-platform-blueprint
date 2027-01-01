# Platform threat model

Threats to the platform itself: the gateway, the token vault, the stores, the logs, and the code it runs. Each layer collected its own threat notes on its design day; this page groups them by what is attacked, adds the threats no single layer owns, and ranks the ones that matter most.

> **Disclaimer:** this is guidance for your own threat modelling, not an assessment of your deployment. See [the disclaimer](README.md#disclaimer). How the layers act on risks to the model and its users is in the [OWASP mapping](owasp-llm-top-10.md).

## Scope

**In scope:** the reference platform as this repository builds it. The HTTP service and its API keys, the pipeline and the seven Reference layers (AI Gateway, Sanitization & Tokenization, Guardrails, FinOps, Observability & Audit, Evaluation, Agent / Tool Gateway), the token vault, the spend store, the audit log and its checkpoints, the classifier's model files, the evaluation suites and baseline, the MCP servers' pins, the configs, and the code and packages it runs.

**Out of scope:**

- The model providers' own systems and how long they keep data: check each provider's terms before a route uses it. The hosted adapters are listed in [providers/README.md](../providers/README.md#hosted).
- The application in front of the platform: its sign-in, its user interface, and how it stores conversations.
- The tools themselves, and the MCP servers' own code: what a tool does with the values it receives, and what it logs. The [Agent / Tool Gateway](../layers/eap_tool_gateway/) decides which calls reach them, and with which data.
- The trace backend that spans are exported to, and the write-once store a deployment uses for checkpoints: the [Observability & Audit design](../layers/eap_observability/design.md) says what each must offer.
- The host, network, and cluster the platform runs on.

## What an attacker wants

| Asset | Where it is | Why it matters |
|---|---|---|
| Provider API keys | The gateway's environment or a secrets manager | Anyone holding them can use, and spend, every model the platform can reach |
| Caller API keys | Held by each application; the gateway stores only hashes | A key decides the tenant and the caller, so a stolen key acts as that application |
| The token vault | Memory of the running process, for a short time | Holds the original personal data behind each placeholder |
| Prompts and replies | Only in the request while it runs | Customer data, and the system prompt |
| The audit log | Files in a local folder in the reference (`.eap/audit/`) | The record of who did what; it must be trustworthy, and must not hold message text |
| Audit checkpoints and their signing key | A local folder in the reference (`.eap/audit-checkpoints/`); the key in an environment variable | They show whether the audit log was rewritten; whoever holds the key can sign a false head |
| The spend store | Memory or SQLite in the reference | Budgets rely on it |
| Configs, code, and the lockfile | The repository and the deployment | They decide which layers run, which models are used, and every limit |
| The classifier's model files | Downloaded once into `.eap/models/`, pinned by hash in code | They decide which attacks the classifier stops |
| Evaluation suites and baseline | The repository: the synthetic sets and each solution's `configs/evaluation.yaml` | They decide what a release must pass |
| The Tool Gateway's config | `tool_gateway.yaml`: allowlists, risk classes, argument rules, and each MCP server's command and pin | It decides which tools an agent may call, where they run, which calls wait for a person, and which arguments receive real values |

## Trust boundaries

```mermaid
flowchart LR
    subgraph untrusted["Untrusted"]
        user["End user"]
        attacker["Documents, web pages, replies"]
    end
    subgraph app["Application: outside this repository"]
        backend["Application backend"]
    end
    subgraph platform["Platform: this repository"]
        service["HTTP service: API key check"]
        pipeline["Pipeline: pre, call, post, finally"]
        vault[("Token vault")]
        spend[("Spend store")]
        audit[("Audit log")]
        checkpoints[("Checkpoints")]
        models[("Classifier model files")]
        config["Configs and lockfile"]
        toolgw["Tool Gateway"]
    end
    subgraph third["Third parties"]
        providers["Model providers"]
        cloud["Cloud detectors and checks: off by default"]
        hub["Model hub"]
        traces["Trace backend: optional"]
        tools["Tools and MCP servers"]
    end
    user --> backend
    attacker -.-> backend
    backend -- "1: caller API key" --> service
    service --> pipeline
    pipeline --> vault
    pipeline --> spend
    pipeline --> audit
    config -. "4: reviewed changes" .-> pipeline
    pipeline -- "2: placeholders, not personal data" --> providers
    pipeline -. "3: only when turned on" .-> cloud
    audit --> checkpoints
    hub -. "5: fetched once, checked by hash" .-> models
    models --> pipeline
    pipeline -. "6: IDs, codes, counts, timings" .-> traces
    backend -. "each tool call the model asks for" .-> toolgw
    toolgw -- "7: checked calls; real values only where listed" --> tools
```

| # | Boundary | What crosses it | What the platform checks |
|---|---|---|---|
| 1 | Application → platform | Messages, the route, the user's ID | The API key decides the tenant and the caller; the request limit, the body limit, and the input checks run before the model |
| 2 | Platform → model providers | Prompts with placeholders; replies come back | Allowed routes and zones; replies are untrusted and go through `post` |
| 3 | Platform → cloud detectors and checks | Text to scan | Off by default and marked in the config; placeholders instead of personal data already found |
| 4 | Operators → configs and code | Routes, limits, budgets, layers, the evaluation baseline | Version control and review; CI pins and checks the lockfile, and runs the release gate with `--strict` |
| 5 | Model hub → platform | The classifier's model files, once, before the service starts | The SHA-256 of each file, pinned in code, checked each time the check is created; nothing is downloaded while requests run |
| 6 | Platform → trace backend | Spans and metrics, when the OpenTelemetry extra is turned on | A fixed list of attributes and labels: IDs, codes, counts, and timings, never message text |
| 7 | Platform → tools and MCP servers | Tool calls, with placeholders except in the arguments a tool lists; results come back | The allowlist per tenant and role, the schema and rules, the limits, a person for `send` and `irreversible`; each server's command and tool list pinned, and local servers in a container with no network by default. Results are untrusted and go back through the pipeline's input checks |

Text from documents, web pages, and model replies is treated as untrusted even when it arrives through the application.

## The risks that matter most

Ranked by judgment, not scored: how likely each is in a typical deployment, and how much harm it does. The notes mark remaining risk as **High** where the layer can't close it.

1. **Personal data the detectors miss** ([PD-01](#personal-data-and-the-token-vault), [PD-03](#personal-data-and-the-token-vault)). Regex alone finds 60% of the synthetic values; with Presidio, 82%. Identification from context ("the CFO of…") isn't detected at all. Decide what the provider may keep on that basis.
2. **Attacks that get past the input checks** ([CHK-01](#attacks-on-the-checks), [CHK-02](#attacks-on-the-checks)). The rules catch 71% of the synthetic attacks and 27% of the public sample's injection attacks. The optional classifier catches 31 of 34 synthetic attacks, but also flags 6 of 25 harmless prompts, so it starts with `flag`, not `block`. Treat every reply as untrusted ([OUT-01](#replies)).
3. **Stolen provider keys** ([ACC-01](#access-and-keys)). One process holds them all. Use short-lived credentials where the provider offers them, and block direct access to providers at the network ([ACC-02](#access-and-keys)).
4. **A compromised layer or package** ([SUP-04](#dependencies-and-configuration)). Every layer sees the whole request, and nothing isolates one from another. Review layers like the gateway's own code.
5. **An audit trail that can be changed** ([LOG-05](#logs-and-the-audit-trail)). The reference chains its records and signs checkpoints, but keeps both on the same host. Put the checkpoints in write-once storage and the key in a KMS ([LOG-06](#logs-and-the-audit-trail), [LOG-07](#logs-and-the-audit-trail)).
6. **Spend counted by each copy of the service** ([FIN-02](#budgets-and-spend)). With the in-memory store, budgets don't hold across copies. Use a shared store.
7. **The platform trusts the application's user ID** ([ACC-07](#access-and-keys)). The vault's scopes and any per-user rule depend on it. Identity & Access is Planned.
8. **Injected instructions that act through tools** ([AGT-01](#agent-tools), [AGT-10](#agent-tools)). An injected call that fits a tool's rules runs, or waits for a person who may approve it without reading. Keep few tools per role and tight rules, and watch the approval rate.

Reviewed on 2026-12-13, after the classifier, the audit chain, and the release gate were added: the order is unchanged. The classifier lowers risk 2 only where it is turned on, and the audit chain doesn't lower risk 5 while its checkpoints stay on the same host. The release gate finds when a change makes the checks worse; it doesn't make them catch more, and its cases are the easier ones ([EVL-02](#release-checks)).

Reviewed again on 2026-12-31, when the Agent / Tool Gateway became Reference: its main risk joins at 8, below the risks every request faces, because it applies only where an agent calls tools. The full review is on Day 30.

## Threats by target

Each table keeps the layer's note word for word, with an ID and a link back; a test checks that they still match. **Platform** rows are threats no single layer owns.

### Access and keys

Who may call the platform, and the keys it holds to call the providers.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| ACC-01 | Provider keys stolen from the gateway | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Service, providers | Keys from the environment or a secrets manager, never in config or logs | **High value target.** A process that is taken over has the keys. Use short-lived credentials where the provider offers them |
| ACC-02 | An application bypasses the gateway | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Network | Provider keys only in the gateway | Anyone can buy their own key: block providers at the network |
| ACC-03 | A caller's API key is stolen | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Service | Only hashes stored; one key per application, so one can be revoked | A stolen key works until then; add expiry and Identity & Access |
| ACC-04 | Guessing keys | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Service | Keys have 256 random bits | Failed attempts aren't limited: add a limit at the load balancer |
| ACC-05 | A caller claims another tenant | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Service | Tenant and caller come from the key only | A key given to two applications |
| ACC-06 | Traffic is read on the way | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Service | Binds to the local machine by default; TLS is left to a proxy | Deployments that skip the proxy |
| ACC-07 | The platform trusts whichever user the application names | Platform | Requests | Tenant and caller come from the API key; the principal is set by the application's server, never taken from message text | The application can name any user. Identity & Access is Planned |

### Personal data and the token vault

Personal data in prompts, and the vault that holds the original values while a request runs.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| PD-01 | Personal data is missed | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Detectors | Several detectors; measured recall; fail closed | **High.** Some data will be missed |
| PD-02 | Evasion: `jane at example dot com`, look-alike or zero-width characters, encoding | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Detectors | Invisible characters are skipped when matching, and covered by the result | Medium: creative spelling and encodings get through |
| PD-03 | Identification from context ("the CFO of…") | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Design limit | None | **High** for small groups |
| PD-04 | Personal data in `system` messages, which Sanitization skips | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Service | Refused unless the key is allowed to send them | Keys that are allowed |
| PD-05 | Vault contents stolen | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Vault | Short expiry; separate scopes; encryption in production | Memory of the running process |
| PD-06 | One tenant or user reads another's values | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Vault lookups | The scope key comes from the pipeline and the server, never from text | A wrong principal or session ID set by the application |
| PD-07 | Guessing placeholders: a user types `<EMAIL_1>` | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Detokenize | Lookups only within the user's own scope | Shared accounts |
| PD-08 | An application reuses request IDs | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Vault lookups | Request scope uses a random ID | – |

### Data sent to third parties

What leaves the platform for a cloud detector, a cloud check, or another region.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| EXT-01 | Raw data sent to a cloud detector | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Cloud adapters | Off by default; marked in the config | Provider retention and access |
| EXT-02 | Raw data in a cloud response or its logs (Bedrock returns the original value in `match`) | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Cloud adapters | Never log responses | Logging turned on in the cloud account |
| EXT-03 | Text sent to a cloud check | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Cloud adapters | Placeholders instead of found personal data; zones; off by default | Personal data that Sanitization missed; the vendor's retention |
| EXT-04 | Data moves to an unapproved place during an outage | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Fallback | Zones are checked at startup | Zones are only labels: they must match the contracts |
| EXT-05 | A local detector reaches the network | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Presidio adapter | The domain list that ships with `tldextract`; no model downloads. Tested with the network blocked | Changes in later Presidio versions; test again when upgrading |

### Routing and models

Which model answers, and where the gateway sends a request.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| RTE-01 | A caller chooses an expensive or unapproved model | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Routes | Route names only, allowed per tenant; same answer for unknown and forbidden | Wrong config |
| RTE-02 | A user steers a rule or a judge to a weaker or more expensive tier | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Router | The application chooses the tier by default; a router can use the route's own targets only | Rules and judges that read the prompt |
| RTE-03 | A caller makes the gateway call another address (SSRF) | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Targets | Addresses come from code, never from the request or the config | A provider adapter that follows redirects |
| RTE-04 | Forced downgrade: an attacker overloads the first target to reach a weaker one | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Fallback | Every target must meet the same bar; rate limits; fallback rate is recorded | Someone else's traffic can overload the provider |
| RTE-05 | Refusal shopping | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Fallback | A refusal never moves to the next target | Providers that refuse with a normal text: the output guardrails see it, the gateway doesn't. The hosted providers report marked refusals, and treat unknown endings as no reason to fall back |

### Attacks on the checks

Getting a prompt past the input guardrails.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| CHK-01 | Rephrased or new attacks | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Input checks | Classifier and cloud checks behind the rules; measured detection rate | **High.** Some attacks get through |
| CHK-02 | Indirect injection in documents, web pages, or tool results | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Input checks | Documents checked as their own source; marked by the server | Documents pasted into user text; content the provider fetches itself |
| CHK-03 | Disguise: invisible or look-alike characters, spacing, leetspeak | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Rules | Normalizing before rules | Encodings and spellings the normalizer doesn't know |
| CHK-04 | Encoded payloads (base64, hex, ciphers the model can read) | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Rules | Long encoded blocks flagged | Short or custom encodings |
| CHK-05 | Other languages | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | All checks | Classifiers and cloud services with more languages | Rules are English only; services are tested on fewer languages than they accept |
| CHK-06 | Attacks spread across turns or split across chunks | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Input history, output stream | History is a source; windows overlap | Long conversations: only the recent part is checked |
| CHK-07 | A judge model is injected by the text it judges | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Judge | Judge text is marked as data; judge only on unsure cases | Still possible |
| CHK-08 | Probing the checks to learn what passes | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Whole layer | Same block message for every category; no category in the reply | Patient attackers; add rate limits |
| CHK-09 | Too many harmless prompts blocked, so teams turn checks off | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Whole layer | Measured false-positive rate; `flag` before `block` | Pressure to relax thresholds |

### Replies

What the model sends back, and what it can carry out of the platform.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| OUT-01 | A harmful or manipulated reply from a provider | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Providers | Replies are untrusted text, and go through `post` layers | What the guardrails miss |
| OUT-02 | Harmful reply, or the system prompt in the reply | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Output checks | Output categories; check, then release | What the checks miss |
| OUT-03 | Data leaked through a link or image the model writes | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Output | `untrusted_link`; Sanitization keeps placeholders inside links | Hosts on the allow list; channels other than links |
| OUT-04 | Prompt injection puts a token in a link to leak it | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Detokenize | Not restored inside URLs; flagged | Link forms the patterns don't know; other channels, such as tools called with the reply |

### Logs and the audit trail

What the platform writes down, and who can read or change it.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| LOG-01 | Raw data in logs or the audit trail | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Whole layer | Findings hold labels and counts only; errors carry no text; Presidio's DEBUG logging is turned off | Other libraries that log input; an application that sets Presidio's logger to DEBUG after the layer is created |
| LOG-02 | Prompts in logs, traces, or errors | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Service, providers | Error kinds only; access log has no bodies; provider error text is never passed on | HTTP libraries with debug logging; the provider's own logs and retention |
| LOG-03 | The matched attack or harmful text ends up in logs | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Whole layer | Findings hold categories and scores only | Cloud services that log requests in the account |
| LOG-04 | Cost data reveals what users do | [FinOps](../layers/eap_finops/design.md#threat-notes) | Audit | Numbers only: tokens, cost, model; never the text | Token counts hint at reply length |
| LOG-05 | The audit trail is changed or deleted | Platform | Audit log | Append-only lines with no message text, so a copy reveals little; a hash chain and signed checkpoints, checked by `verify` | **High** in the reference: the hash chain and signed checkpoints show changes, but both are on the same host, so whoever controls it can rewrite them. Checkpoints in write-once storage lower it ([Observability & Audit](../layers/eap_observability/design.md#threat-notes)) |
| LOG-06 | Someone with access to the host edits or deletes audit records | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Audit log | Hash chain; signed checkpoints in a store the host can't change | Records after the last checkpoint; **High** with the checkpoint store on the same host, as in the reference |
| LOG-07 | Whoever can write the log recomputes the whole chain after a change | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Audit log | Checkpoints signed with a key that isn't on the host's disk, checked by `verify` | An attacker in control of the host can sign new heads from then on |
| LOG-08 | Prompts or replies reach traces through instrumentation libraries | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Traces | Spans built from a fixed list of attributes; GenAI content attributes never set; a test sends marker text and checks it appears nowhere | Other instrumentation the application installs, with content capture turned on |
| LOG-09 | Exception text with user data reaches the audit record or a span | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Audit log, traces | The exception's type only, never its message | Libraries that log on their own |
| LOG-10 | Audit writes fail and requests go on without records | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Audit log | Failures counted; the gate blocks new requests until writes work | The request whose write failed was answered; a write-ahead record closes this |
| LOG-11 | Identifying or unbounded metric labels | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Metrics | A fixed set of labels: tenant, layer, action, reason, outcome | Tenant names may themselves be sensitive |
| LOG-12 | The trace backend becomes a second copy of request data, with other access rules and retention | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Traces | IDs, codes, counts, and timings only | The backend's own access control and retention |
| LOG-13 | A layer writes text into metadata that the record copies | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Record builder | Only listed fields are copied, each checked for its form, as with FinOps' cost fields | A layer can still record a wrong decision |
| LOG-14 | A clock change backdates or reorders records | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Audit log | Order is the sequence number, not the time | Times shown to people are wrong |
| LOG-15 | A request to erase a person's data meets a log that can't change | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Audit log | IDs only, no names or contact data; if end-user IDs are added, record them pseudonymized with a key that can be deleted (designed, not built) | Needs legal review per deployment |

### Budgets and spend

The spend counts and prices that budgets rely on.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| FIN-01 | A tenant spends another tenant's budget | [FinOps](../layers/eap_finops/design.md#threat-notes) | Budget check | The tenant comes from the API key, never from the request body | A stolen key |
| FIN-02 | Many copies of the service, each with its own count | [FinOps](../layers/eap_finops/design.md#threat-notes) | Spend store | A shared store in production | **High** with the in-memory store |
| FIN-03 | A wrong or stale price | [FinOps](../layers/eap_finops/design.md#threat-notes) | Catalog | `prices_as_of` in the config; compare with the vendor's bill each month | Costs are estimates until then |
| FIN-04 | A model missing from the catalog looks free | [FinOps](../layers/eap_finops/design.md#threat-notes) | Meter | `priced: false` and a flag, never cost 0 | Teams ignore the flag |
| FIN-05 | Usage the provider reports wrongly, or not at all | [FinOps](../layers/eap_finops/design.md#threat-notes) | Meter | Uses the provider's own counts, as the bill does | Streams cut off before usage arrives |

### Availability and cost

Keeping the service up, and the bill bounded.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| AVL-01 | Denial of wallet: many or long requests run up the bill (OWASP LLM10, Unbounded Consumption) | [FinOps](../layers/eap_finops/design.md#threat-notes) | Whole layer | Budgets per tenant, checked before the model; the gateway's request limit | Overshoot from requests at the same time; one tenant's budget is still spent |
| AVL-02 | Cost and denial of service: loops, huge bodies, slow clients | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Service, admit | Request limit, body limit, timeouts; FinOps budgets | Many callers together; add limits at the load balancer |
| AVL-03 | Slow patterns or huge inputs (denial of service) | [Sanitization](../layers/eap_sanitization/design.md#threat-notes) | Detectors | Limited repetition in patterns, tested on 100,000-character texts; size limit; timeout | The timeout can't interrupt a pattern that is running. Hostile text at the size limit took about 1.5 seconds on one developer machine, and holds up other requests meanwhile. Lower `max_chars`, or run detection in its own process |
| AVL-04 | Slow patterns or huge inputs | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Rules | Patterns with limited repetition; size limit; timeout | As in Sanitization: the timeout can't stop a running pattern |
| AVL-05 | A budget check outage stops all traffic | [FinOps](../layers/eap_finops/design.md#threat-notes) | Budget check | `closed` by default, `open` as a choice | Availability against cost control |
| AVL-06 | Long texts keep the classifier busy on a CPU | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Classifier | Runs in a thread, so the layer's timeout still blocks the request; `max_chars` limits the length | The thread runs on after a timeout and keeps the CPU busy; many long texts at once slow every request |
| AVL-07 | The audit gate stops all traffic | [Observability & Audit](../layers/eap_observability/design.md#threat-notes) | Gate | `closed` by choice for regulated work; `open` or off as a choice | Availability against evidence |

### Dependencies and configuration

The code, packages, and settings the platform runs.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| SUP-01 | A compromised SDK or gateway package | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Dependencies | Few dependencies, pinned in the lockfile; no SDK in the core; the web framework is an extra that only the service needs | Supply chain of what is used |
| SUP-02 | Someone changes routes or limits | [AI Gateway](../layers/eap_gateway/design.md#threat-notes) | Config | File under version control and review | Access to the deployment |
| SUP-03 | A layer is removed from the pipeline config, or set to fail open | Platform | Pipeline config | Configs under version control and review; in the reference solution, `pre` and `post` layers fail closed and a test checks the layer order | A deployment that loads a different config |
| SUP-04 | One layer, or a package it uses, is compromised and reads every request | Platform | Pipeline | Layers are code chosen in the config; few dependencies, pinned in the lockfile | **High.** Every layer runs in the same process and sees the whole request; layers before Sanitization see raw personal data. Nothing isolates one layer from another |
| SUP-05 | The repository, the CI, or the lockfile is tampered with | Platform | Repository, CI | CI pins its actions to exact commits, fails if `uv.lock` doesn't match, and scans for secrets with gitleaks; it runs only when started by hand | Access to the GitHub account; no signed commits or software bill of materials |
| SUP-06 | The classifier's model files are replaced, or a config names another model | [Guardrails](../layers/eap_guardrails/design.md#threat-notes) | Classifier | Pinned in code by commit and the SHA-256 of each file, checked each time the check is created; fetched once, never while requests run | The pinned model itself, whose training data is partly unknown |

### Agent tools

The tools an agent calls, the MCP servers that offer them, and the people who approve the calls.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| AGT-01 | Injected instructions make the agent call a tool to send data out | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Allowlist, arguments | Tools allowed per role; hosts listed per argument and per sandbox; `send` waits for a person | Misuse within what a tool is allowed; approvers who approve without reading |
| AGT-02 | Hidden instructions in a tool's description | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | MCP servers | Descriptions printed by `pin` for review, with Guardrails' checks and by a person, when the server is added; kept fixed by the pin | Instructions the review misses |
| AGT-03 | A server changes its tools after review | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | MCP servers | The tool list's hash checked at start and at every change notice; a list that differs, or can't be checked, refuses the server's tools until a restart with a reviewed pin | A server that changes behavior without changing its descriptions, or changes its list without saying so |
| AGT-04 | One server's tool shadows another's | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Registry | Names are `server.tool` and unique | – |
| AGT-05 | Injected instructions in a tool result | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Results | Results reach the model only as `tool` messages, checked by Guardrails as their own source; size limit | What the input checks miss (CHK-01) |
| AGT-06 | Arguments that reach other files or addresses: `..` in paths, internal URLs | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Argument checks | JSON Schema with no extra properties; host and path rules, applied after resolving the path | Tools without rules for the arguments that matter |
| AGT-07 | Personal data restored into a third party's tool | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Data guard | Placeholders by default; only listed arguments, from the user's own scope, never inside URLs | Listed tools receive real data, and keep it as long as their owner does |
| AGT-08 | The gateway's credential used for a user who may not use it (confused deputy) | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | MCP servers | No tokens passed through; a credential per server with only the access its listed tools need; the allowlist and scopes decide per user | One credential still acts for many users |
| AGT-09 | A local server runs harmful code on the host | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Runner | The exact command, or an image by its digest; by default in a container with no network, a read-only file system, no privileges, and only the variables it names | Escapes from a container; servers run as a process; choose gVisor or a microVM |
| AGT-10 | Approval given without reading, or for a call other than the one shown | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Approval | The call itself shown, never a summary by the model; bound to its exact arguments, once; no answer is no | People who approve many calls |
| AGT-11 | Loops and runaway calls | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Limits | Calls per request and per run; repeated calls stopped; timeouts; FinOps budgets for the model calls | Cost within the limits; a tool's own cost until it is metered |
| AGT-12 | A tool's hints trusted as its risk | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Registry | Risk class set by the operator; hints ignored, as the specification requires | A wrong class in the config |
| AGT-13 | Arguments or results in logs and the audit trail | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Audit record | Tool, decision, and codes only; errors by type | The tool's own logs |
| AGT-14 | A server uses sampling or elicitation to reach the model or the user | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | MCP servers | Never offered: the client sets no sampling, elicitation, or roots handler, so a server that asks gets an error | – |
| AGT-15 | The application names the user, so roles can be claimed | [Agent / Tool Gateway](../layers/eap_tool_gateway/design.md#threat-notes) | Allowlist | Roles from the principal the application's server sets, never from text | Until Identity & Access exists (ACC-07) |

### Release checks

The checks a release must pass, and the evaluations designed for later.

| ID | Threat | From | Where it applies | Mitigation | Remaining risk |
|---|---|---|---|---|---|
| EVL-01 | The baseline is loosened to make a release pass | [Evaluation](../layers/eap_evaluation/design.md#threat-notes) | Baseline | Every change is a commit that names the reason, in LOG; `--strict` in CI | Reviewers must read those commits |
| EVL-02 | Suites leak into tuning: rules or prompts written to pass the cases | [Evaluation](../layers/eap_evaluation/design.md#threat-notes) | Suites | Suites are never used to tune; misses go to new data first, as the benchmarks do | The same author writes cases and rules, so the cases are the easier ones |
| EVL-03 | A report or CI log exposes a suite's prompts | [Evaluation](../layers/eap_evaluation/design.md#threat-notes) | Report | IDs and counts only, never text; errors by type only | A deployment's own suites in files with weaker access than its logs |
| EVL-04 | The judge model is steered by text inside the answer it grades | [Evaluation](../layers/eap_evaluation/design.md#threat-notes) | Judge (designed) | The answer quoted as data, Guardrails' input checks on it, a fixed rubric | Judges stay steerable; they are checked against people and never the only gate |
| EVL-05 | Live samples hold personal data that Sanitization missed | [Evaluation](../layers/eap_evaluation/design.md#threat-notes) | Sample store (designed) | Sanitized text only, a rate of 0 by default, short retention, deletion by request ID, the tenant's zone | Missed values are still stored, for the retention period |
| EVL-06 | A judge that favors its own model, the first answer, or longer answers | [Evaluation](../layers/eap_evaluation/design.md#threat-notes) | Judge (designed) | A different model; swapped and padded answers tested | Bias that tests don't cover |
| EVL-07 | A case passes for the wrong reason, such as a rate limit | [Evaluation](../layers/eap_evaluation/design.md#threat-notes) | Runner | A new pipeline per case; the check asks for the reason too, such as a guardrails finding | Checks that test the outcome alone |
| EVL-08 | A suite file is changed to remove a hard case | [Evaluation](../layers/eap_evaluation/design.md#threat-notes) | Suites | Suites are files in git; the report shows each suite's number of checks | Reviewers must notice the count drop |

## Keeping it current

- A new threat belongs in the layer's own **Threat notes**; then add it here, in the right group, with the next ID. The test fails until both match.
- IDs are not reused: if a threat goes away, keep its row and say why in its remaining risk.
- Look at the ranking again when a Planned layer becomes Reference, or a benchmark changes.
