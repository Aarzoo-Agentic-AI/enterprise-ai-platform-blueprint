# Guardrails: Extension Points

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| … | `eap_guardrails.…` | … | … |

## Worked example

A complete, minimal plug-in, from code to configuration.

1. **Write the plug-in**

   ```python
   # my_plugin.py
   ...
   ```

2. **Register it in the pipeline config**

   ```yaml
   # pipeline.yaml
   ...
   ```

3. **Test it**

   ```
   uv run pytest
   ```

## Rules for plug-ins

- Depend only on `eap_contracts`, never on another layer's package.
- Respect the layer's `timeout_ms`; the pipeline applies the fail mode on timeout.
- Return findings instead of raising errors for expected cases (for example, "nothing found").
- Never log raw prompts or restored personal data.
