import asyncio
import re
import runpy
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

BENCHMARKS = Path(__file__).parents[1]
RESULTS = BENCHMARKS / "results" / "finops.md"


@pytest.fixture
def bench(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    return runpy.run_path(str(BENCHMARKS / "finops.py"))


def test_the_hand_worked_numbers_are_right(bench: dict[str, Any]) -> None:
    """The expected values are typed in by hand; check the arithmetic in them, too."""
    prices = {
        "mock-1": (Decimal("0.50"), Decimal("1.50")),
        "example-large": (Decimal(3), Decimal(15)),
    }
    for case in bench["CASES"]:
        if case.expected is None or case.path == "blocked_before":
            continue
        inp, out = prices[case.model]
        total = case.input_tokens * inp + case.output_tokens * out
        assert total / 1_000_000 == Decimal(case.expected), case.title
        assert Decimal(case.working.rsplit("= ", 1)[1].replace(",", "")) == total, case.title


def test_the_published_checked_part_matches_the_code(bench: dict[str, Any], tmp_path: Path) -> None:
    async def checked() -> list[str]:
        return list(
            bench["checked_lines"](
                await bench["check_costs"](tmp_path),
                await bench["month_total"](tmp_path),
                await bench["budget_run"](tmp_path),
            )
        )

    lines = asyncio.run(checked())
    published = RESULTS.read_text(encoding="utf-8")
    assert "\n".join(lines) in published
    assert not any(line.endswith("| NO |") for line in lines)


def test_the_published_results_have_the_rows_the_code_measures(
    bench: dict[str, Any], tmp_path: Path
) -> None:
    async def tiny() -> str:
        checked = bench["checked_lines"](
            await bench["check_costs"](tmp_path),
            await bench["month_total"](tmp_path),
            await bench["budget_run"](tmp_path),
        )
        overshoot = await bench["at_once"](tmp_path)
        library, http = await bench["measure_all"](3, 1, tmp_path)
        return str(bench["report"](checked, overshoot, library, http, 3))

    def rows(text: str) -> list[str]:
        return [line.split("|")[1] for line in text.splitlines() if line.startswith("|")]

    assert rows(RESULTS.read_text(encoding="utf-8")) == rows(asyncio.run(tiny()))


def test_the_readme_quotes_the_published_numbers() -> None:
    published = RESULTS.read_text(encoding="utf-8")
    readme = (BENCHMARKS / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith("| FinOps |"))
    quoted = re.findall(r"p50 ([\d.]+) ms, p95 ([\d.]+) ms", row)
    assert len(quoted) == 3
    for p50, p95 in quoted:
        assert f"| {p50} ms | {p95} ms |" in published
