# Adapters

Optional plug-ins for AI Gateway, such as a shared limiter, each in its own subfolder and installed as an extra (`uv sync --extra <name>`). The core skeleton never depends on them.

Model providers aren't here: they are in [providers/](../../../../providers/), because other layers can use them, too.
