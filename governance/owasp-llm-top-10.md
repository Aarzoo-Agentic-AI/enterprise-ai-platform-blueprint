# OWASP Top 10 for LLM Applications: risk → layer → control

Which layers act on each risk, the controls that already work in this repository, and what is left to the application or the platform team.

> **Disclaimer:** this mapping shows how the layers can **support** these controls. It is guidance, not a guarantee of compliance, and not legal advice. See [the disclaimer](README.md#disclaimer).

## Edition

This mapping uses the **[2025 edition](https://genai.owasp.org/llm-top-10/)**, the one OWASP publishes as a downloadable guide. OWASP also lists a [2026 edition](https://genai.owasp.org/top-10-for-llm-applications-2026/), but its page doesn't say whether it is final, and its download link still opens the 2025 guide (checked on 2026-12-13). The 2026 edition renumbers the risks, and lists Hidden Context Exposure where 2025 has System Prompt Leakage. The **2026** column gives each risk's number there, so the mapping can be read with either edition. Pairing System Prompt Leakage with Hidden Context Exposure is this repository's reading: the 2026 page doesn't say it replaces it.

## The matrix

"Reference" layers have working code, tests, and measured numbers; "Planned" layers have a one-page README and an interface stub only. Coverage says what works today:

- **Working controls:** reference code in the pipeline, tested, and measured where a number makes sense.
- **Some controls:** reference code covers part of the risk; the rest is planned or left to you.
- **Design only:** only Planned layers act on it.
- **Mostly outside the runtime:** the risk arises before a request is sent, for example in training data.

| 2025 | Risk | 2026 | Layers that act on it | Coverage today |
|---|---|---|---|---|
| [LLM01](#llm012025-prompt-injection) | Prompt Injection | LLM01 | [Guardrails](../layers/eap_guardrails/) (Reference), [Sanitization & Tokenization](../layers/eap_sanitization/) (Reference), [Agent / Tool Gateway](../layers/eap_tool_gateway/) (Reference), [Red Teaming](../layers/eap_redteam/) (Planned) | Working controls |
| [LLM02](#llm022025-sensitive-information-disclosure) | Sensitive Information Disclosure | LLM02 | [Sanitization & Tokenization](../layers/eap_sanitization/) (Reference), [AI Gateway](../layers/eap_gateway/) (Reference), [Guardrails](../layers/eap_guardrails/) (Reference), [Policy Engine](../layers/eap_policy/) (Planned), [Observability & Audit](../layers/eap_observability/) (Reference) | Working controls |
| [LLM03](#llm032025-supply-chain) | Supply Chain | LLM04 | [AI Gateway](../layers/eap_gateway/) (Reference), [Evaluation](../layers/eap_evaluation/) (Reference) | Some controls |
| [LLM04](#llm042025-data-and-model-poisoning) | Data and Model Poisoning | LLM05 | [Evaluation](../layers/eap_evaluation/) (Reference), [Red Teaming](../layers/eap_redteam/) (Planned), [Semantic Cache](../layers/eap_cache/) (Planned) | Mostly outside the runtime |
| [LLM05](#llm052025-improper-output-handling) | Improper Output Handling | LLM10 | [Guardrails](../layers/eap_guardrails/) (Reference), [Sanitization & Tokenization](../layers/eap_sanitization/) (Reference), [Validation](../layers/eap_validation/) (Planned) | Some controls |
| [LLM06](#llm062025-excessive-agency) | Excessive Agency | LLM03 | [Agent / Tool Gateway](../layers/eap_tool_gateway/) (Reference), [Policy Engine](../layers/eap_policy/) (Planned), [Identity & Access](../layers/eap_identity/) (Planned) | Some controls |
| [LLM07](#llm072025-system-prompt-leakage) | System Prompt Leakage | LLM08 | [Guardrails](../layers/eap_guardrails/) (Reference), [Prompt Registry](../layers/eap_prompts/) (Planned) | Some controls |
| [LLM08](#llm082025-vector-and-embedding-weaknesses) | Vector and Embedding Weaknesses | LLM09 | [Semantic Cache](../layers/eap_cache/) (Planned), [Policy Engine](../layers/eap_policy/) (Planned) | Design only |
| [LLM09](#llm092025-misinformation) | Misinformation | LLM07 | [Guardrails](../layers/eap_guardrails/) (Reference), [Evaluation](../layers/eap_evaluation/) (Reference) | Some controls |
| [LLM10](#llm102025-unbounded-consumption) | Unbounded Consumption | LLM06 | [AI Gateway](../layers/eap_gateway/) (Reference), [FinOps](../layers/eap_finops/) (Reference), [Validation](../layers/eap_validation/) (Planned) | Working controls |

The biggest gaps today: there is no retrieval layer (LLM08), which is design only, and no reference solution runs an agent yet, so the Agent / Tool Gateway's controls for LLM06 are tested in its own code only, until the IT helpdesk agent on Day 26.

## LLM01:2025 Prompt Injection

Text written by a user, or hidden in a document the application adds, makes the model ignore its instructions.

- **In this repo:**
  - Input guardrails check the user's text and each document as its own source, after removing invisible and look-alike characters: [rules.py](../layers/eap_guardrails/reference/src/eap_guardrails/rules.py), [normalize.py](../layers/eap_guardrails/reference/src/eap_guardrails/normalize.py). A block stops the request before the model, and the client gets the same message for every category.
  - Measured: 24 of 34 synthetic attacks caught, 0 of 25 harmless prompts flagged; on the public SPML sample, 16 of 60 injection-style attacks: [results](../benchmarks/results/guardrails.md).
  - If an injection makes the model put a placeholder in a link to leak it, Sanitization doesn't restore the value there, and output guardrails block links to hosts not on the allow list: [restore.py](../layers/eap_sanitization/reference/src/eap_sanitization/restore.py).
  - A local prompt-injection classifier runs behind the rules as an optional extra, off unless a config names it: [classifier.py](../layers/eap_guardrails/reference/src/eap_guardrails/classifier.py). Measured on the same texts: 31 of 34 synthetic attacks caught, but 6 of 25 harmless prompts flagged, so it starts with `flag`, not `block`; 148 of 150 SPML attacks, an upper bound: [why this model, and its gaps](../layers/eap_guardrails/design.md#the-classifier). AWS, Azure, and Google Cloud checks plug in the same way: [adapters.py](../layers/eap_guardrails/reference/src/eap_guardrails/adapters.py) (stubs).
  - The release gate replays the 59 synthetic prompts and 20 replies through the regulated chatbot's whole pipeline; an attack that was caught and now gets through fails the release. The 16 known misses are listed, each with a reason: [evaluation.yaml](../solutions/regulated-chatbot/configs/evaluation.yaml).
  - The Agent / Tool Gateway limits what an injected instruction can do with tools: only the tools allowed for the tenant and role, arguments checked against each tool's schema and rules, and a person for calls that send data out: [gateway.py](../layers/eap_tool_gateway/reference/src/eap_tool_gateway/gateway.py). A tool's description reaches the model only as reviewed: each MCP server's tool list is pinned by its hash, and a server that changes it is refused: [servers.py](../layers/eap_tool_gateway/reference/src/eap_tool_gateway/servers.py).
- **Planned:** Red Teaming runs attack suites against the pipeline.
- **Left to you:** treat the reply as untrusted; give the model no more access than the user has. Rephrased attacks and other languages get past the rules: see the [guardrails threat notes](../layers/eap_guardrails/design.md#threat-notes).

## LLM02:2025 Sensitive Information Disclosure

Personal data or secrets reach the model provider, the logs, or another user.

- **In this repo:**
  - Personal data is replaced with placeholders before the model and restored only for the user who sent it, within their own scope: [layer.py](../layers/eap_sanitization/reference/src/eap_sanitization/layer.py), [vault.py](../layers/eap_sanitization/reference/src/eap_sanitization/vault.py). The layer fails closed.
  - Measured: regex finds 56 of 93 synthetic values; regex and Presidio together 533 of 725 on the public Gretel sample: [results](../benchmarks/results/sanitization.md).
  - The gateway refuses `system` messages, which Sanitization doesn't scan, unless the caller's key allows them: [keys.py](../layers/eap_gateway/reference/src/eap_gateway/keys.py). Each route lists the zones its models may run in, checked at startup: [config.py](../layers/eap_gateway/reference/src/eap_gateway/config.py).
  - Audit records, spans, metrics, and logs hold IDs, codes, counts, and costs, never message text or provider error text; a value a layer writes is copied only if it has the form of a code: [record.py](../layers/eap_observability/reference/src/eap_observability/record.py), [trace.py](../layers/eap_observability/reference/src/eap_observability/trace.py). Tests check the demo's audit trail for the customer's name and email, and send marker text that must reach no record, span, or metric.
  - Output guardrails block a reply that repeats the system prompt.
  - The release gate checks, for 62 synthetic prompts, that each marked value never reaches the model and that the values come back to the user; 42 known misses are listed, mostly names, addresses, and employee IDs: [evaluation.yaml](../solutions/regulated-chatbot/configs/evaluation.yaml).
- **Planned:** the Policy Engine decides per data class what may be sent where.
- **Left to you:** names, addresses, and identification from context are often missed; decide what the provider may keep. See the [sanitization threat notes](../layers/eap_sanitization/design.md#threat-notes).

## LLM03:2025 Supply Chain

A model, a package, or a provider that the application depends on is compromised or not what it claims.

- **In this repo:**
  - Each tenant may use only the routes it is allowed, and each route only its listed models and zones: [config.py](../layers/eap_gateway/reference/src/eap_gateway/config.py).
  - Few dependencies, pinned in [uv.lock](../uv.lock); no provider SDK in the core; the hosted adapters share the same HTTP code: [http.py](../providers/hosted/src/eap_provider_hosted/http.py). Presidio and its spaCy model are an optional extra, pinned too.
  - Public datasets are downloaded from a pinned commit and checked by SHA-256: [DATASETS.md](../benchmarks/DATASETS.md).
  - The classifier's model is pinned in code by commit and the SHA-256 of each file, fetched once outside the repo, and checked each time the check is created; a config can't name another model: [classifier.py](../layers/eap_guardrails/reference/src/eap_guardrails/classifier.py). Its training data is partly unknown: see the [design](../layers/eap_guardrails/design.md#the-classifier).
- **Planned:** Evaluation suites with golden answers test a new model or version before a route uses it. The release gate runs today with a test model, so it checks the platform's layers, not a provider's model.
- **Left to you:** a software bill of materials, signature checks, and scanning of dependencies; vetting providers and their terms; model provenance. See the [gateway threat notes](../layers/eap_gateway/design.md#threat-notes).

## LLM04:2025 Data and Model Poisoning

Training, fine-tuning, or retrieval data is changed to plant a backdoor or a bias.

- **In this repo:** nothing trains or fine-tunes models. The benchmarks are never used to tune the detectors or rules, and their public data is pinned by hash. The release gate finds changed behavior in the platform's own checks before a release, for the chatbot's suites.
- **Planned:** Red Teaming and Evaluation's live samples catch changed behavior in a model; the Semantic Cache keeps entries per tenant, so one tenant can't plant answers for another.
- **Left to you:** where the model and its data come from; checks on any data you fine-tune with or retrieve from.

## LLM05:2025 Improper Output Handling

The application passes the model's reply to a browser, a shell, a database, or another system without checking it.

- **In this repo:**
  - Output guardrails check each reply, and in streams each window, before it is released: unsafe content and links to hosts not on the allow list: [rules.py](../layers/eap_guardrails/reference/src/eap_guardrails/rules.py). Measured: 7 of 11 synthetic bad replies caught, 0 of 9 harmless ones flagged. The release gate replays all 20 before a release.
  - An application that expects JSON can ask for a schema check: [schema.py](../layers/eap_guardrails/reference/src/eap_guardrails/schema.py).
  - Sanitization doesn't restore personal data inside links.
- **Planned:** Validation checks the shape and size of every reply.
- **Left to you:** encode the reply for where it goes (HTML, SQL, shell); never run it as code.

## LLM06:2025 Excessive Agency

An agent has more tools, permissions, or freedom than its task needs, so a mistake or an injection does real harm.

- **In this repo:**
  - The Agent / Tool Gateway decides which tools an agent may call, per tenant and role, empty by default; checks each call's arguments against the tool's schema and rules (hosts, paths, ranges, patterns); stops loops with limits per request and per run; and records every call without its arguments: [gateway.py](../layers/eap_tool_gateway/reference/src/eap_tool_gateway/gateway.py).
  - Calls that send data out or can't be undone wait for a person, bound to the exact call, and no answer is no: [approval.py](../layers/eap_tool_gateway/reference/src/eap_tool_gateway/approval.py). Risk classes are set by the operator, never taken from a server's hints.
  - MCP servers are pinned to the tool list that was reviewed, and local ones run in a container with no network by default: [servers.py](../layers/eap_tool_gateway/reference/src/eap_tool_gateway/servers.py). Measured: under 0.5 ms added per call at p95: [results](../benchmarks/results/tools.md).
  - The reference solution still gives the model no tools; the IT helpdesk agent on Day 26 will.
- **Planned:** the Policy Engine decides per tenant and role from wider rules; Identity & Access gives every layer the real principal.
- **Left to you:** least privilege for each tool; a person approves actions that can't be undone.

## LLM07:2025 System Prompt Leakage

The system prompt, or what it contains, is revealed to the user. It becomes a problem when the prompt holds secrets or rules the application relies on.

- **In this repo:**
  - Input guardrails catch requests for the system prompt among their injection patterns.
  - Output guardrails block a reply that repeats the system prompt: the `system_prompt_leak` check in [rules.py](../layers/eap_guardrails/reference/src/eap_guardrails/rules.py).
- **Planned:** the Prompt Registry keeps system prompts versioned and reviewed, with no secrets in them.
- **Left to you:** never put keys or access rules in a prompt; enforce them in code.

## LLM08:2025 Vector and Embedding Weaknesses

Retrieval data leaks between users or tenants, or is changed to steer answers.

- **In this repo:** no retrieval layer yet. Input guardrails check retrieved documents as their own source, if the application marks them.
- **Planned:** the Semantic Cache keeps embeddings and answers separate per tenant; the Policy Engine decides who may read which data.
- **Left to you:** access control in the vector store, per tenant and user.

## LLM09:2025 Misinformation

The model states something false with confidence, and people or systems act on it.

- **In this repo:** a schema check for replies that must be JSON. Nothing checks whether a reply is true: the release gate checks what the platform's layers do, with a test model, not what a model answers.
- **Planned:** Evaluation measures answer quality before a release, with golden answers and a judge model, and on samples of live traffic; both are [designed, not built](../layers/eap_evaluation/design.md).
- **Left to you:** ground answers in your own sources and show them; a person reviews answers where a mistake matters.

## LLM10:2025 Unbounded Consumption

Many or long requests run up the bill or slow the service for everyone ("denial of wallet").

- **In this repo:**
  - The gateway's admission check limits requests per tenant per minute; the service limits body size and sets timeouts: [layer.py](../layers/eap_gateway/reference/src/eap_gateway/layer.py), [service.py](../layers/eap_gateway/reference/src/eap_gateway/service.py).
  - FinOps checks each tenant's monthly budget before the model and meters every request, blocked ones too: [budget.py](../layers/eap_finops/reference/src/eap_finops/budget.py), [meter.py](../layers/eap_finops/reference/src/eap_finops/meter.py). Over HTTP, a budget block is a 429.
- **Planned:** Validation limits the size of prompts and the number of tokens asked for.
- **Left to you:** limits at the load balancer across many callers; a store shared by all copies of the service. See the [FinOps threat notes](../layers/eap_finops/design.md#threat-notes).

## Sources

- [OWASP Top 10 for LLM Applications 2025](https://genai.owasp.org/llm-top-10/)
- [OWASP Top 10 for LLM Applications 2026](https://genai.owasp.org/top-10-for-llm-applications-2026/), and its [Hidden Context Exposure](https://genai.owasp.org/llm2026/llm082026-hidden-context-exposure/) page
