"""Measure the sanitization detectors. `uv run tasks.py bench sanitization`.

Two parts:
- The regex detector on the synthetic PII prompts, and the custom detector example. Runs
  anywhere; a test checks that the published part matches the code.
- Regex, Presidio, and both together, on the synthetic prompts and on a sample of the public
  Gretel dataset. It needs the presidio extra and a download; without them it is skipped, and
  `--write` writes nothing.

The scoring rules are in README.md. The results are in results/sanitization.md.
"""

from __future__ import annotations

import asyncio
import runpy
import sys
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from importlib.metadata import version
from pathlib import Path
from typing import NamedTuple

import pii_dataset
from gateway import percentile

from eap_sanitization import (
    Detector,
    RegexDetector,
    Selected,
    Span,
    build_detectors,
    find,
    load_config,
)

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "sanitization.md"
REFERENCE = HERE.parent / "layers/eap_sanitization/reference"

# Needs a custom detector, so it is measured on its own.
CUSTOM = {"EMPLOYEE_ID"}
CUSTOM_FILE = REFERENCE / "examples/employee_id.py"

# The settings the docs recommend: regex, and Presidio with min_score 0.5.
PRESIDIO_CONFIG = REFERENCE / "examples/presidio.yaml"
PRESIDIO_HEADING = "## Regex and Presidio side by side"
WARM_UP = 5  # texts run before timing starts; Presidio's first calls are slower


class Score:
    def __init__(self) -> None:
        self.marked: Counter[str] = Counter()
        self.covered: Counter[str] = Counter()
        self.right_label: Counter[str] = Counter()
        self.found: Counter[str] = Counter()
        self.correct: Counter[str] = Counter()

    def add(
        self,
        entities: list[pii_dataset.Entity],
        spans: list[Span],
        ignored: Sequence[pii_dataset.Entity] = (),
    ) -> None:
        for entity in entities:
            self.marked[entity.label] += 1
            touching = [s for s in spans if s.start < entity.end and entity.start < s.end]
            hidden = {place for s in touching for place in range(s.start, s.end)}
            if hidden.issuperset(range(entity.start, entity.end)):
                self.covered[entity.label] += 1
                self.right_label[entity.label] += all(s.label == entity.label for s in touching)
        for span in spans:
            overlaps = any(e.start < span.end and span.start < e.end for e in entities)
            # A finding on an ignored value counts neither for nor against the detector.
            if not overlaps and any(i.start < span.end and span.start < i.end for i in ignored):
                continue
            self.found[span.label] += 1
            self.correct[span.label] += overlaps


def ratio(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "–"


def total(counter: Counter[str], labels: set[str] | None = None) -> int:
    return sum(n for label, n in counter.items() if labels is None or label in labels)


def recall(score: Score, labels: set[str] | None = None) -> str:
    return ratio(total(score.covered, labels), total(score.marked, labels))


def precision(score: Score, labels: set[str] | None = None) -> str:
    return ratio(total(score.correct, labels), total(score.found, labels))


def right_label(score: Score, labels: set[str] | None = None) -> str:
    return ratio(total(score.right_label, labels), total(score.covered, labels))


def row(name: str, score: Score, labels: set[str] | None = None) -> str:
    cells = [recall(score, labels), precision(score, labels), right_label(score, labels)]
    return f"| {name} | {' | '.join(cells)} |"


async def measure(detector: Detector, labels: set[str]) -> tuple[Score, dict[str, Score]]:
    everything = Score()
    kinds: dict[str, Score] = {}
    for example in pii_dataset.load():
        entities = [e for e in example.entities if e.label in labels]
        spans = await find(example.text, [Selected(detector)])
        everything.add(entities, spans)
        kinds.setdefault(example.kind, Score()).add(entities, spans)
    return everything, kinds


def synthetic_report() -> str:
    everything, kinds = asyncio.run(measure(RegexDetector(), pii_dataset.LABELS - CUSTOM))
    custom_detector = runpy.run_path(str(CUSTOM_FILE))["EmployeeIdDetector"]()
    custom, _ = asyncio.run(measure(custom_detector, CUSTOM))
    head = ["| {} | Recall | Precision | Right label |", "|---|---|---|---|"]
    labels = sorted(everything.marked.keys() | everything.found.keys())
    lines = [
        "# Sanitization: regex and Presidio",
        "",
        "Written by `uv run tasks.py bench sanitization --write`. Don't edit it by hand.",
        "What the columns mean, and the limits of these numbers:",
        "[README.md](../README.md#how-sanitization-is-scored)",
        "and [DATASETS.md](../DATASETS.md#synthetic-pii-prompts).",
        "",
        "## Regex on synthetic prompts",
        "",
        head[0].format("Label"),
        head[1],
        *(row(f"`{label}`", everything, {label}) for label in labels),
        row("**All**", everything),
        "",
        "The custom detector example (`employee_id`), measured on its own:",
        "",
        head[0].format("Label"),
        head[1],
        row("`EMPLOYEE_ID`", custom),
        "",
        "The regex detector again, per kind of prompt:",
        "",
        head[0].format("Kind of prompt"),
        head[1],
        *(row(f"`{kind}`", score) for kind, score in kinds.items()),
        "",
    ]
    return "\n".join(lines)


# Regex and Presidio side by side.


class Case(NamedTuple):
    text: str
    entities: list[pii_dataset.Entity]
    ignored: list[pii_dataset.Entity]
    failing_luhn: list[pii_dataset.Entity]


class Compared(NamedTuple):
    scores: dict[str, Score]
    luhn: dict[str, Score]  # recall only: card numbers that fail the Luhn check
    times: dict[str, list[float]]  # milliseconds per text


def detector_sets() -> dict[str, list[Selected]]:
    """From presidio.yaml. Raises RuntimeError without the presidio extra."""
    regex, presidio = build_detectors(load_config(PRESIDIO_CONFIG))
    return {"Regex": [regex], "Presidio": [presidio], "Regex + Presidio": [regex, presidio]}


def synthetic_cases() -> list[Case]:
    return [
        Case(example.text, [e for e in example.entities if e.label not in CUSTOM], [], [])
        for example in pii_dataset.load()
    ]


def gretel_cases(sample: Iterable[pii_dataset.PublicExample]) -> list[Case]:
    return [Case(row.text, row.entities, row.ignored, row.failing_luhn) for row in sample]


async def compare(cases: Sequence[Case], sets: dict[str, list[Selected]]) -> Compared:
    """Every text goes through each set in turn, so a busy moment hits them all."""
    result = Compared({n: Score() for n in sets}, {n: Score() for n in sets}, {n: [] for n in sets})
    for case in cases[:WARM_UP]:
        for detectors in sets.values():
            await find(case.text, detectors)
    for case in cases:
        for name, detectors in sets.items():
            start = time.perf_counter()
            spans = await find(case.text, detectors)
            result.times[name].append((time.perf_counter() - start) * 1000)
            result.scores[name].add(case.entities, spans, case.ignored)
            result.luhn[name].add(case.failing_luhn, spans)
    return result


def side_by_side(compared: Compared, luhn_row: bool) -> list[str]:
    names = list(compared.scores)
    scores = list(compared.scores.values())
    head = [f"| {{}} | {' | '.join(names)} |", "|---|" + "---|" * len(names)]

    def cells(values: Iterable[str]) -> str:
        return " | ".join(values)

    marked = sorted(set().union(*(s.marked.keys() for s in scores)))
    found = sorted(set().union(*(s.found.keys() for s in scores)))
    lines = [
        "Values fully hidden (recall):",
        "",
        head[0].format("Label"),
        head[1],
        *(f"| `{label}` | {cells(recall(s, {label}) for s in scores)} |" for label in marked),
    ]
    if luhn_row:
        luhn = compared.luhn.values()
        lines.append(f"| `CREDIT_CARD` failing the Luhn check | {cells(recall(s) for s in luhn)} |")
    lines += [
        f"| **All** | {cells(recall(s) for s in scores)} |",
        "",
        "Findings that overlap a labeled value (precision),",
        "and hidden values that also got the right label:",
        "",
        head[0].format("Label found"),
        head[1],
        *(f"| `{label}` | {cells(precision(s, {label}) for s in scores)} |" for label in found),
        f"| **All** | {cells(precision(s) for s in scores)} |",
        f"| **Right label** | {cells(right_label(s) for s in scores)} |",
    ]
    return lines


def checked_lines(synthetic: Compared, gretel: Compared) -> list[str]:
    """The part that is the same on every run."""
    versions = ", ".join(
        f"{name} {version(package)}"
        for name, package in [
            ("Presidio analyzer", "presidio-analyzer"),
            ("spaCy", "spacy"),
            ("en_core_web_lg", "en-core-web-lg"),
        ]
    )
    return [
        PRESIDIO_HEADING,
        "",
        "Settings from",
        "[presidio.yaml](../../layers/eap_sanitization/reference/examples/presidio.yaml):",
        f"regex, and Presidio with `min_score: 0.5`. {versions}.",
        "",
        f"### Synthetic prompts ({len(synthetic_cases())})",
        "",
        *side_by_side(synthetic, luhn_row=False),
        "",
        f"### Gretel PII masking, sample of {pii_dataset.GRETEL_SAMPLE_SIZE}",
        "",
        "Labels the benchmark doesn't use, such as `city` or `customer_id`, are ignored:",
        "a finding on one counts neither for nor against a detector.",
        "[Label mapping and known label errors](../DATASETS.md#gretel-pii-masking-english).",
        "",
        *side_by_side(gretel, luhn_row=True),
        "",
    ]


def timing_lines(gretel: Compared) -> list[str]:
    return [
        "Time per text on the Gretel sample, in the order they ran, after "
        f"{WARM_UP} warm-up texts. One computer; compare the order of magnitude only.",
        "",
        "| Detectors | p50 | p95 |",
        "|---|---|---|",
        *(
            f"| {name} | {percentile(values, 50):.2f} ms | {percentile(values, 95):.2f} ms |"
            for name, values in gretel.times.items()
        ),
        "",
    ]


def presidio_report(sample: list[pii_dataset.PublicExample]) -> tuple[list[str], list[str]]:
    sets = detector_sets()

    async def both() -> tuple[Compared, Compared]:
        return await compare(synthetic_cases(), sets), await compare(gretel_cases(sample), sets)

    synthetic, gretel = asyncio.run(both())
    return checked_lines(synthetic, gretel), timing_lines(gretel)


def main(args: list[str]) -> int:
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    text = synthetic_report()
    try:
        sample = pii_dataset.gretel_sample()
        checked, timing = presidio_report(sample)
    except (ImportError, OSError, RuntimeError) as error:
        print(text)
        # The type only: an error's message could repeat what it was reading.
        print(f"Regex vs. Presidio skipped ({type(error).__name__}). It needs the presidio")
        print("extra (uv sync --all-packages --extra presidio) and the Gretel download.")
        if "--write" in args:
            print("Nothing written: the results need both parts.")
            return 1
        return 0
    text += "\n" + "\n".join(checked + timing)
    print(text)
    if "--write" in args:
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
