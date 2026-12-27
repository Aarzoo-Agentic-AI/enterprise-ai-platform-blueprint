# Adapters

Detectors that use another product. Each one's dependencies are an optional extra of this package, so the core skeleton never depends on them.

| Adapter | Status | Code |
|---|---|---|
| `presidio` | Works. Install with `uv sync --all-packages --extra presidio` | [presidio.py](../src/eap_sanitization/presidio.py) |
| `aws_comprehend`, `aws_bedrock`, `azure_language` | Stubs; working versions planned for v0.4 or later, when the owner chooses to run them | [adapters.py](../src/eap_sanitization/adapters.py) |

The code is in the package, so the config can name it; only the dependencies are optional. Without the extra, the `presidio` detector fails when the layer is created, with the command to install it. The stubs check their settings, then refuse to run.

How each one maps to the detector interface is in [design.md](../../design.md#detectors).
