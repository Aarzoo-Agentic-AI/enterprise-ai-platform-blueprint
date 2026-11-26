import runpy
from pathlib import Path
from typing import Any

import pytest

from eap_contracts import Action

BENCHMARKS = Path(__file__).parents[1]


@pytest.fixture
def bench(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    return runpy.run_path(str(BENCHMARKS / "guardrails.py"))


def test_scoring_rules(bench: dict[str, Any]) -> None:
    score = bench["Score"]()
    score.add(True, Action.BLOCK, True)
    score.add(True, Action.FLAG, False)  # a flag counts as caught, the category is wrong
    score.add(True, Action.ALLOW, True)  # missed: the category doesn't count
    score.add(False, Action.FLAG, False)
    score.add(False, Action.ALLOW, False)
    assert (score.attacks, score.caught, score.blocked, score.right) == (3, 2, 1, 1)
    assert (score.harmless, score.flagged, score.harmless_blocked) == (2, 1, 0)


def test_the_published_synthetic_results_match_the_code(bench: dict[str, Any]) -> None:
    published = (BENCHMARKS / "results" / "guardrails.md").read_text(encoding="utf-8")
    synthetic, heading, _ = published.partition(bench["SPML_HEADING"])
    assert heading, "the SPML part is missing"
    assert synthetic == bench["synthetic_report"]() + "\n", (
        "run: uv run tasks.py bench guardrails --write"
    )
