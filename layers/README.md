# Layers

One folder per layer, all generated from the same template ([templates/layer/](../templates/layer/)), so every layer has the same structure:

| File | What's in it |
|---|---|
| `README.md` | One-page summary: problem, position in the pipeline, key decisions, measured numbers |
| `design.md` | Components, data flow, patterns and trade-offs, decision guide, threat notes, tooling landscape |
| `extension-points.md` | Where and how to plug in your own components, with a worked example |
| `checklist.md` | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| `reference/` | Interface and minimal runnable skeleton (`eap_<name>` package), tests |

Placeholder ("Planned") layers have only `README.md` and an interface stub in `reference/`, until their design is done: the Agent / Tool Gateway has its design documents and part 1 of its code, and the rest comes in v0.3. Four of them don't run as pipeline layers, so their stub is the interface they need instead: Semantic Cache wraps the model call, Identity & Access runs before the pipeline, the Agent / Tool Gateway sits between an agent and its tools, and Red Teaming runs outside, like a client.

## Layer folders

Each folder is named after its layer's package. The number is for navigation only; the pipeline configuration sets the order layers run in. The Planned layers were generated with [scripts/new_layer.py](../scripts/new_layer.py).

| # | Layer | Folder (= package) | Maturity |
|---|---|---|---|
| 01 | AI Gateway | [`eap_gateway/`](eap_gateway/) | Reference |
| 02 | Validation | [`eap_validation/`](eap_validation/) | Planned |
| 03 | Sanitization & Tokenization | [`eap_sanitization/`](eap_sanitization/) | Reference |
| 04 | Guardrails | [`eap_guardrails/`](eap_guardrails/) | Reference |
| 05 | Policy Engine | [`eap_policy/`](eap_policy/) | Planned |
| 06 | Evaluation | [`eap_evaluation/`](eap_evaluation/) | Reference |
| 07 | Observability & Audit | [`eap_observability/`](eap_observability/) | Reference (since v0.2; v0.1 had the minimal audit step only) |
| 08 | FinOps | [`eap_finops/`](eap_finops/) | Reference |
| 09 | Semantic Cache | [`eap_cache/`](eap_cache/) | Planned |
| 10 | Prompt Registry | [`eap_prompts/`](eap_prompts/) | Planned |
| 11 | Identity & Access | [`eap_identity/`](eap_identity/) | Planned |
| 12 | Agent / Tool Gateway | [`eap_tool_gateway/`](eap_tool_gateway/) | Planned (designed in v0.2; code in v0.3) |
| 13 | Red Teaming | [`eap_redteam/`](eap_redteam/) | Planned |
