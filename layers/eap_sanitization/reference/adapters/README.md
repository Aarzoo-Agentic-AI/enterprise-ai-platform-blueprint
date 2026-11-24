# Adapters

Optional plug-ins for Sanitization & Tokenization, each in its own subfolder and installed as an extra (`uv sync --extra <name>`). The core skeleton never depends on them.

| Adapter | Status |
|---|---|
| `presidio` | Stub; working version planned for v0.1 |
| `aws_comprehend`, `aws_bedrock`, `azure_language` | Stubs; working versions planned for v0.2 |

The stubs are in [adapters.py](../src/eap_sanitization/adapters.py): they check their settings, then refuse to run. Working adapters get their own subfolder here.

How each one maps to the detector interface is in [design.md](../../design.md#detectors).
