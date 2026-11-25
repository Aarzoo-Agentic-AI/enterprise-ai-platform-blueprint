import runpy
from pathlib import Path
from typing import Any

import pytest

from eap_sanitization import Span

BENCHMARKS = Path(__file__).parents[1]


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


def test_the_published_results_match_the_code(bench: dict[str, Any]) -> None:
    published = (BENCHMARKS / "results" / "sanitization.md").read_text(encoding="utf-8")
    assert published == bench["report"](), "run: uv run tasks.py bench sanitization --write"
