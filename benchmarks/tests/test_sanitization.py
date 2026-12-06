import asyncio
import runpy
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import pytest

from eap_sanitization import Span

BENCHMARKS = Path(__file__).parents[1]
GRETEL_FILE = BENCHMARKS / ".cache" / "gretel-e06eb1499ca8.parquet"


@pytest.fixture
def bench(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    return runpy.run_path(str(BENCHMARKS / "sanitization.py"))


def score(
    bench: dict[str, Any], entities: list[tuple[int, int, str]], spans: list[tuple[int, int, str]]
) -> tuple[int, int, int, int]:
    """Fully hidden, with the right label, findings, correct findings."""
    entity = bench["pii_dataset"].Entity
    result = bench["Score"]()
    result.add(
        [entity(*e) for e in entities],
        [Span(start=start, end=end, label=label) for start, end, label in spans],
    )
    counters = (result.covered, result.right_label, result.found, result.correct)
    hidden, right, found, correct = (counter.total() for counter in counters)
    return hidden, right, found, correct


@pytest.mark.parametrize(
    ("spans", "expected"),
    [
        ([(2, 8, "EMAIL")], (1, 1, 1, 1)),
        ([(0, 9, "EMAIL")], (1, 1, 1, 1)),  # too much is still hidden
        ([(2, 8, "PERSON")], (1, 0, 1, 1)),  # hidden, wrong label
        ([(2, 7, "EMAIL")], (0, 0, 1, 1)),  # half hidden is a miss
        ([(2, 5, "EMAIL"), (5, 8, "EMAIL")], (1, 1, 2, 2)),  # hidden together
        ([(2, 5, "EMAIL"), (5, 8, "PERSON")], (1, 0, 2, 2)),
        ([(2, 4, "EMAIL"), (5, 8, "EMAIL")], (0, 0, 2, 2)),  # one character left
        ([(8, 9, "EMAIL")], (0, 0, 1, 0)),  # next to it
        ([], (0, 0, 0, 0)),
    ],
)
def test_scoring_rules(
    bench: dict[str, Any], spans: list[tuple[int, int, str]], expected: tuple[int, ...]
) -> None:
    assert score(bench, [(2, 8, "EMAIL")], spans) == expected


def test_a_finding_on_an_ignored_value_counts_neither_way(bench: dict[str, Any]) -> None:
    entity = bench["pii_dataset"].Entity
    result = bench["Score"]()
    result.add(
        [entity(0, 4, "PERSON")],
        [
            Span(start=0, end=4, label="PERSON"),
            Span(start=10, end=16, label="ADDRESS"),  # on the ignored city: left out
            Span(start=20, end=24, label="PHONE"),  # on nothing: a false positive
        ],
        [entity(10, 16, "city")],
    )
    assert (result.found.total(), result.correct.total()) == (2, 1)


def test_the_published_regex_results_match_the_code(bench: dict[str, Any]) -> None:
    published = (BENCHMARKS / "results" / "sanitization.md").read_text(encoding="utf-8")
    regex, heading, _ = published.partition(bench["PRESIDIO_HEADING"])
    assert heading, "the Presidio part is missing"
    assert regex == bench["synthetic_report"]() + "\n", (
        "run: uv run tasks.py bench sanitization --write"
    )


class Finds:
    """A detector that finds the given words, with the given label."""

    def __init__(self, words: dict[str, str]) -> None:
        self.words = words

    async def detect(self, text: str) -> list[Span]:
        return [
            Span(start=text.index(word), end=text.index(word) + len(word), label=label)
            for word, label in self.words.items()
            if word in text
        ]


def test_the_side_by_side_tables(bench: dict[str, Any]) -> None:
    entity = bench["pii_dataset"].Entity
    text = "Ana at 4242 in Lisbon"
    case = bench["Case"](
        text,
        [entity(0, 3, "PERSON"), entity(7, 11, "CREDIT_CARD")],
        [entity(15, 21, "city")],
        [entity(7, 11, "CREDIT_CARD")],
    )
    sets = {
        "A": [bench["Selected"](Finds({"4242": "CREDIT_CARD", "at": "PHONE"}))],
        "B": [bench["Selected"](Finds({"Ana": "PERSON", "Lisbon": "ADDRESS"}))],
    }
    compared = asyncio.run(bench["compare"]([case], sets))
    assert [len(times) for times in compared.times.values()] == [1, 1]
    assert bench["side_by_side"](compared, luhn_row=True) == [
        "Values fully hidden (recall):",
        "",
        "| Label | A | B |",
        "|---|---|---|",
        "| `CREDIT_CARD` | 1/1 (100%) | 0/1 (0%) |",
        "| `PERSON` | 0/1 (0%) | 1/1 (100%) |",
        "| `CREDIT_CARD` failing the Luhn check | 1/1 (100%) | 0/1 (0%) |",
        "| **All** | 1/2 (50%) | 1/2 (50%) |",
        "",
        "Findings that overlap a labeled value (precision),",
        "and hidden values that also got the right label:",
        "",
        "| Label found | A | B |",
        "|---|---|---|",
        "| `CREDIT_CARD` | 1/1 (100%) | – |",
        "| `PERSON` | – | 1/1 (100%) |",
        "| `PHONE` | 0/1 (0%) | – |",
        "| **All** | 1/2 (50%) | 1/1 (100%) |",
        "| **Right label** | 1/1 (100%) | 1/1 (100%) |",
    ]


def test_the_detector_sets_come_from_the_documented_config(bench: dict[str, Any]) -> None:
    pytest.importorskip("presidio_analyzer")
    sets = bench["detector_sets"]()
    regex, presidio = sets["Regex + Presidio"]
    assert sets["Regex"] == [regex] and sets["Presidio"] == [presidio]
    assert (regex.min_score, presidio.min_score) == (0.0, 0.5)


needs_both = pytest.mark.skipif(
    find_spec("presidio_analyzer") is None or not GRETEL_FILE.exists(),
    reason="needs the presidio extra and the Gretel file in benchmarks/.cache",
)


@needs_both
def test_the_published_presidio_results_match_the_code(bench: dict[str, Any]) -> None:
    published = (BENCHMARKS / "results" / "sanitization.md").read_text(encoding="utf-8")
    checked, timing = bench["presidio_report"](bench["pii_dataset"].gretel_sample())
    assert "\n".join(checked) in published
    rows = [line.split("|")[1] for line in timing if line.startswith("|")]
    assert all(f"|{row}|" in published for row in rows)
