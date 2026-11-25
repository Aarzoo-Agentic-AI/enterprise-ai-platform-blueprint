import asyncio
import re
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

BENCHMARKS = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def bench() -> dict[str, Any]:
    return runpy.run_path(str(BENCHMARKS / "gateway.py"))


@pytest.mark.parametrize(("percent", "expected"), [(50, 50), (95, 95), (99, 99), (100, 100)])
def test_percentiles(bench: dict[str, Any], percent: int, expected: int) -> None:
    values = [float(number) for number in range(100, 0, -1)]
    assert bench["percentile"](values, percent) == expected
    assert bench["percentile"]([7.0], percent) == 7


def test_added_is_the_difference_between_percentiles(bench: dict[str, Any]) -> None:
    times = {"a": [1.0] * 100, "b": [3.0] * 90 + [9.0] * 10}
    assert bench["added"](times, "b", "a") == "| b | a | 2.00 ms | 8.00 ms |"


def test_the_published_results_have_the_rows_the_code_measures(bench: dict[str, Any]) -> None:
    library, http = asyncio.run(bench["measure_all"](3, 1))
    assert all(len(values) == 3 for values in [*library.values(), *http.values()])
    published = (BENCHMARKS / "results" / "gateway.md").read_text(encoding="utf-8")

    def rows(text: str) -> list[str]:
        return [line.split("|")[1] for line in text.splitlines() if line.startswith("|")]

    assert rows(published) == rows(bench["report"](library, http, 3))


def test_the_readme_quotes_the_published_numbers() -> None:
    published = (BENCHMARKS / "results" / "gateway.md").read_text(encoding="utf-8")
    readme = (BENCHMARKS / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith("| AI Gateway |"))
    quoted = re.findall(r"p50 ([\d.]+) ms, p95 ([\d.]+) ms", row)
    assert len(quoted) == 4
    for p50, p95 in quoted:
        assert f"| {p50} ms | {p95} ms |" in published


@pytest.mark.parametrize("args", [["--write"], ["other"], ["gateway", "other"]])
def test_run_refuses_unknown_names_and_a_write_without_a_name(args: list[str]) -> None:
    command = [sys.executable, str(BENCHMARKS / "run.py"), *args]
    assert subprocess.run(command, capture_output=True).returncode == 2
