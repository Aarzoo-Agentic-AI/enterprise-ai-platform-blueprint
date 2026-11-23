# Templates

## `layer/`

The standard layer template. Every folder under `layers/` is generated from it, so all layers share the same structure. Each layer folder is named after its package, for example `layers/eap_sanitization/`.

Don't copy it by hand; use the generator:

```
uv run scripts/new_layer.py sanitization "Sanitization & Tokenization" --number 03 --summary "Detects personal data and masks, redacts, or tokenizes it."
```

Add `--maturity planned` for a placeholder layer (README and interface stub only).

Placeholders use `${name}` syntax and are filled in by the generator:

| Placeholder | Example |
|---|---|
| `${number}` | `03` |
| `${title}` | `Sanitization & Tokenization` |
| `${summary}` | One-sentence summary |
| `${name}` | `sanitization` |
| `${package}` | `eap_sanitization` |
| `${dist}` | `eap-sanitization` |
| `${class_name}` | `Sanitization` |
| `${maturity_badge}` | `🟢 Reference` or `⚪ Planned` |
| `${files_table}` | The README's file list, matching the files the layer has |

The folder `reference/src/_package_/` is renamed to the import name (for example `eap_sanitization`).
