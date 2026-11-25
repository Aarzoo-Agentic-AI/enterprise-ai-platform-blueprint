"""Measure the regex detector on the synthetic PII prompts. `uv run tasks.py bench sanitization`.

The scoring rules are in README.md. The results are in results/sanitization.md; a test checks
that the file matches the code.
"""

from __future__ import annotations

import asyncio
import runpy
import sys
from collections import Counter
from pathlib import Path

import pii_dataset

from eap_sanitization import Detector, RegexDetector, Selected, Span, find

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "sanitization.md"

# Needs a custom detector, so it is measured on its own.
CUSTOM = {"EMPLOYEE_ID"}
CUSTOM_FILE = HERE.parent / "layers/eap_sanitization/reference/examples/employee_id.py"


class Score:
    def __init__(self) -> None:
        self.marked: Counter[str] = Counter()
        self.covered: Counter[str] = Counter()
        self.right_label: Counter[str] = Counter()
        self.found: Counter[str] = Counter()
        self.correct: Counter[str] = Counter()

    def add(self, entities: list[pii_dataset.Entity], spans: list[Span]) -> None:
        for entity in entities:
            self.marked[entity.label] += 1
            touching = [s for s in spans if s.start < entity.end and entity.start < s.end]
            hidden = {place for s in touching for place in range(s.start, s.end)}
            if hidden.issuperset(range(entity.start, entity.end)):
                self.covered[entity.label] += 1
                self.right_label[entity.label] += all(s.label == entity.label for s in touching)
        for span in spans:
            self.found[span.label] += 1
            overlaps = any(e.start < span.end and span.start < e.end for e in entities)
            self.correct[span.label] += overlaps


def ratio(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "–"


def row(name: str, score: Score, labels: set[str] | None = None) -> str:
    def total(counter: Counter[str]) -> int:
        return sum(n for label, n in counter.items() if labels is None or label in labels)

    recall = ratio(total(score.covered), total(score.marked))
    precision = ratio(total(score.correct), total(score.found))
    right = ratio(total(score.right_label), total(score.covered))
    return f"| {name} | {recall} | {precision} | {right} |"


async def measure(detector: Detector, labels: set[str]) -> tuple[Score, dict[str, Score]]:
    everything = Score()
    kinds: dict[str, Score] = {}
    for example in pii_dataset.load():
        entities = [e for e in example.entities if e.label in labels]
        spans = await find(example.text, [Selected(detector)])
        everything.add(entities, spans)
        kinds.setdefault(example.kind, Score()).add(entities, spans)
    return everything, kinds


def report() -> str:
    everything, kinds = asyncio.run(measure(RegexDetector(), pii_dataset.LABELS - CUSTOM))
    custom_detector = runpy.run_path(str(CUSTOM_FILE))["EmployeeIdDetector"]()
    custom, _ = asyncio.run(measure(custom_detector, CUSTOM))
    head = ["| {} | Recall | Precision | Right label |", "|---|---|---|---|"]
    labels = sorted(everything.marked.keys() | everything.found.keys())
    lines = [
        "# Sanitization: regex detector on synthetic prompts",
        "",
        "Written by `uv run tasks.py bench sanitization --write`. Don't edit it by hand.",
        "What the columns mean, and the limits of these numbers:",
        "[README.md](../README.md#how-sanitization-is-scored)",
        "and [DATASETS.md](../DATASETS.md#synthetic-pii-prompts).",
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


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    text = report()
    print(text)
    if "--write" in sys.argv[1:]:
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_text(text, encoding="utf-8", newline="\n")
