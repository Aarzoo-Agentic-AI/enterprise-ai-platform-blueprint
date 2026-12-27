# Adapters

Optional plug-ins for Guardrails, installed as extras (`uv sync --all-packages --extra <name>`). The core skeleton never depends on them.

| Adapter | Status |
|---|---|
| `aws_bedrock_guardrails`, `azure_prompt_shields`, `gcp_model_armor` | Stubs since v0.1; working versions planned for v0.4 or later, when the owner chooses to run them |
| `classifier`: a small open prompt-injection model, run locally | Works since v0.2, as the `classifier` extra. It lives in [classifier.py](../src/eap_guardrails/classifier.py), because the layer itself registers it |

The stubs check their settings at startup; calling one raises `NotBuilt`, and the layer fails closed. Working adapters get their own subfolder here.

How each one maps to the check interface is in [design.md](../../design.md#cloud-checks).
