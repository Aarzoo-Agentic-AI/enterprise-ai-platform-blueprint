# Adapters

Optional plug-ins for Sanitization & Tokenization, each in its own subfolder and installed as an extra (`uv sync --extra <name>`). The core skeleton never depends on them.

| Adapter | Status |
|---|---|
| `presidio/` | Planned for v0.1 |
| `aws_comprehend/`, `aws_bedrock/`, `azure_language/` | Stubs planned for v0.1; working versions planned for v0.2 |

How each one maps to the detector interface is in [design.md](../../design.md#detectors).
