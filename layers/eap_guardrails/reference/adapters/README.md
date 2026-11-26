# Adapters

Optional plug-ins for Guardrails, each in its own subfolder and installed as an extra (`uv sync --extra <name>`). The core skeleton never depends on them.

| Adapter | Status |
|---|---|
| `aws_bedrock_guardrails`, `azure_prompt_shields`, `gcp_model_armor` | Stubs planned for v0.1 (Day 10); working versions planned for v0.2 |
| A small open prompt-injection classifier | Planned for v0.2 |

The stubs will check their settings, then refuse to run. Working adapters get their own subfolder here.

How each one maps to the check interface is in [design.md](../../design.md#cloud-checks).
