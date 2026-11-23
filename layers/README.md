# Layers

One folder per layer, all generated from the same template ([templates/layer/](../templates/layer/)), so every layer has the same structure:

| File | What's in it |
|---|---|
| `README.md` | One-page summary: problem, position in the pipeline, key decisions, measured numbers |
| `design.md` | Components, data flow, patterns and trade-offs, decision guide, threat notes, tooling landscape |
| `extension-points.md` | Where and how to plug in your own components, with a worked example |
| `checklist.md` | NFRs, risks and limits, anti-patterns, production-readiness checklist |
| `reference/` | Interface and minimal runnable skeleton (`eap_<name>` package), tests |

Placeholder ("Planned") layers have only `README.md` and an interface stub in `reference/`.

## Layer folders

Each folder is named after its layer's package. Folders are created as each layer's work starts. The number is for navigation only; the pipeline configuration sets the order layers run in.

| # | Layer | Folder (= package) | v0.1 scope |
|---|---|---|---|
| 01 | AI Gateway | `eap_gateway/` | Reference |
| 02 | Validation | `eap_validation/` | Planned |
| 03 | Sanitization & Tokenization | `eap_sanitization/` | Reference |
| 04 | Guardrails | `eap_guardrails/` | Reference |
| 05 | Policy Engine | `eap_policy/` | Planned |
| 06 | Evaluation | `eap_evaluation/` | Planned |
| 07 | Observability & Audit | `eap_observability/` | Planned (minimal audit step in v0.1) |
| 08 | FinOps | `eap_finops/` | Reference |
| 09 | Semantic Cache | `eap_cache/` | Planned |
| 10 | Prompt Registry | `eap_prompts/` | Planned |
| 11 | Identity & Access | `eap_identity/` | Planned |
| 12 | Agent / Tool Gateway | `eap_tool_gateway/` | Planned |
| 13 | Red Teaming | `eap_redteam/` | Planned |
