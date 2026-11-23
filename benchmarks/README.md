# Benchmarks

Measured numbers for each layer, so designs are backed by evidence, not claims.

Each result states the **dataset**, a **baseline** to compare against, and its **limitations**. Numbers come from small synthetic datasets and samples of public datasets; they show behavior, not production performance.

| Layer | Metric | Dataset | Result | Baseline | Limitations |
|---|---|---|---|---|---|
| Sanitization & Tokenization | Precision / recall per entity type | Planned | – | Regex vs. Presidio | – |
| Guardrails | Detection rate, false-positive rate | Planned | – | – | – |
| AI Gateway | Latency added | Planned | – | Direct provider call | – |
| All layers | Latency per layer (p50 / p95) | Planned | – | – | – |

Datasets, their sources, licenses, and why each contains no real personal data are listed in `DATASETS.md` (added with the first dataset). See the data rule in [SECURITY.md](../SECURITY.md).
