import asyncio
import re
import runpy
from pathlib import Path
from typing import Any

import pytest

from eap_pipeline import load_config
from eap_regulated_chatbot import CONFIGS

BENCHMARKS = Path(__file__).parents[1]
RESULTS = BENCHMARKS / "results" / "layers.md"


@pytest.fixture
def bench(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    return runpy.run_path(str(BENCHMARKS / "layers.py"))


def rows(text: str) -> list[str]:
    return [line.split("|")[1].strip() for line in text.splitlines() if line.startswith("| ")]


def test_the_published_results_have_the_rows_the_code_measures(bench: dict[str, Any]) -> None:
    tiny = asyncio.run(bench["run_all"](3, 1))
    assert rows(RESULTS.read_text(encoding="utf-8")) == rows(tiny)
    headings = [line for line in tiny.splitlines() if line.startswith("## ")]
    assert headings == [f"## {case.title}" for case in bench["CASES"]]


def test_each_table_lists_the_configs_layers_in_order() -> None:
    config = load_config(CONFIGS / "pipeline.yaml")
    stages = {"pre": config.pre, "post": config.post, "finally": config.finally_}
    every = [f"`{stage}` `{name}`" for stage, names in stages.items() for name in names]
    finally_ = [f"`finally` `{name}`" for name in config.finally_]
    before_the_model = [f"`pre` `{name}`" for name in config.pre] + finally_
    published = RESULTS.read_text(encoding="utf-8").split("\n## ")[1:]
    measured = [[row for row in rows(part) if row.startswith("`")] for part in published]
    assert measured == [every, before_the_model, every]


def test_a_request_that_ends_otherwise_stops_the_benchmark(
    bench: dict[str, Any], tmp_path: Path
) -> None:
    case = bench["CASES"][0]._replace(outcome="blocked")
    bench["measure"].__globals__["CASES"] = [case]
    with pytest.raises(RuntimeError, match="Allowed: ended allowed"):
        asyncio.run(bench["measure"](1, 0, tmp_path))


def test_the_readme_quotes_the_published_numbers() -> None:
    published = RESULTS.read_text(encoding="utf-8")
    readme = (BENCHMARKS / "README.md").read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith("| All layers |"))
    quoted = re.findall(r"p50 ([\d.]+) ms, p95 ([\d.]+) ms", row)
    assert len(quoted) == 4
    for p50, p95 in quoted:
        assert f"| {p50} ms | {p95} ms |" in published


def test_the_solution_readme_quotes_the_published_numbers() -> None:
    published = RESULTS.read_text(encoding="utf-8")
    readme = (BENCHMARKS.parent / "solutions/regulated-chatbot/README.md").read_text("utf-8")
    section = readme.split("## Time per layer", 1)[1].split("\n## ", 1)[0]
    quoted = re.findall(r"([\d.]+) / ([\d.]+) ms", section)
    assert len(quoted) == 6
    for p50, p95 in quoted:
        assert f"| {p50} ms | {p95} ms |" in published
    for p50 in re.findall(r"\(([\d.]+) ms|takes ([\d.]+) ms", section):
        assert f"| {next(v for v in p50 if v)} ms |" in published
