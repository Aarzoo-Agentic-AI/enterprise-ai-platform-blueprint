# Benchmarks

Measured numbers for each layer, so designs are backed by evidence, not claims.

Each result states the **dataset**, a **baseline** to compare against, and its **limitations**. Numbers come from small synthetic datasets and samples of public datasets; they show behavior, not production performance.

| Layer | Metric | Dataset | Result | Baseline | Limitations |
|---|---|---|---|---|---|
| Sanitization & Tokenization | Precision / recall per entity type | [Synthetic PII prompts](DATASETS.md#synthetic-pii-prompts) (62 prompts, 93 values) | Regex: recall 56/93 (60%), precision 56/58 (97%). Names 5/30, addresses 0/7, other data 51/56. [Details](results/sanitization.md) | Presidio: planned | Small and self-graded: the same author wrote the data and the detector. [More](DATASETS.md#synthetic-pii-prompts) |
| | | [Gretel PII masking](DATASETS.md#gretel-pii-masking-english) (sample) | Not run yet | Regex vs. Presidio: planned | – |
| Guardrails | Detection rate, false-positive rate | Planned | – | – | – |
| AI Gateway | Latency added | Planned | – | Direct provider call | – |
| All layers | Latency per layer (p50 / p95) | Planned | – | – | – |

Datasets, their sources, licenses, and why each contains no real personal data are listed in [DATASETS.md](DATASETS.md). See the data rule in [SECURITY.md](../SECURITY.md#data-rule).

Run them with `uv run tasks.py bench`. After a change to the detector, run `uv run tasks.py bench --write`; a test fails if the published numbers don't match the code.

## How sanitization is scored

Decided before the detector was written, so the rules can't be fitted to the result.

| Measure | Meaning |
|---|---|
| **Recall** | Share of marked values that are **fully** covered by findings of any label. A half-hidden value is a miss, because the rest leaks |
| **Precision** | Share of findings that overlap a marked value |
| **Label accuracy** | Share of covered values that also got the right label |

- Recall and label accuracy are reported per marked label, precision per label found, always with counts.
- Results are also shown per kind of prompt, so `hard` and `language` aren't hidden in an average.
- Findings on labels a detector supports but the dataset doesn't mark, such as organizations, are left out.
- `known_names` is empty during the benchmark.
- The custom employee ID detector is measured on its own, so it doesn't raise the total.
