import asyncio
import importlib.util
import re
import runpy
from pathlib import Path
from typing import Any

import pytest

BENCHMARKS = Path(__file__).parents[1]
RESULTS = BENCHMARKS / "results" / "tools.md"


@pytest.fixture
def bench(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    return runpy.run_path(str(BENCHMARKS / "tools.py"))


def test_the_target_is_checked_at_p95(bench: dict[str, Any]) -> None:
    times = {name: [1.0] * 100 for pair in bench["ADDED"] for name in pair}
    assert all(line.endswith("| yes |") for line in bench["within"](times)[2:])
    times[bench["READ"]] = [1.0] * 90 + [7.0] * 10  # p95 is 7 ms: 6 ms added
    assert f"| {bench['READ']} | 6.00 ms | NO |" in bench["within"](times)


@pytest.mark.skipif(importlib.util.find_spec("mcp") is None, reason="needs the mcp extra")
def test_the_published_results_have_the_rows_the_code_measures(bench: dict[str, Any]) -> None:
    times = asyncio.run(bench["measure_all"](3, 1))
    assert all(len(values) == 3 for values in times.values())

    def rows(text: str) -> list[str]:
        return [line.split("|")[1] for line in text.splitlines() if line.startswith("|")]

    assert rows(RESULTS.read_text(encoding="utf-8")) == rows(bench["report"](times, 3))


def test_the_published_paths_keep_to_the_target() -> None:
    published = RESULTS.read_text(encoding="utf-8")
    part = published.split("## Against the target", 1)[1].split("## ", 1)[0]
    verdicts = re.findall(r"\| (yes|NO) \|$", part, re.MULTILINE)
    assert verdicts == ["yes"] * 5


def test_the_readme_quotes_the_published_numbers() -> None:
    published = RESULTS.read_text(encoding="utf-8")
    readme = (BENCHMARKS / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith("| Agent / Tool Gateway |"))
    quoted = re.findall(r"p50 ([\d.]+) ms, p95 ([\d.]+) ms", row)
    assert len(quoted) == 3
    for p50, p95 in quoted:
        assert f"| {p50} ms | {p95} ms |" in published
