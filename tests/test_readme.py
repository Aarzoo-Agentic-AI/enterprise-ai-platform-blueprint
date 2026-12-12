"""The root README's diagram, demo excerpt, numbers, and layer table match their sources."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")

MERMAID = re.compile(r"```mermaid\n.*?\n```", re.DOTALL)
# Counts (24/34), shares (71%), and timings (3.03 ms) in a result.
NUMBER = re.compile(r"\d+/\d+|\d+%|\d+\.\d+ ms|\d+ of \d+")


def section(text: str, heading: str) -> str:
    start = text.index(f"\n## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def table_rows(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        if line.startswith("|") and not line.startswith("|---"):
            rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return rows[1:]  # without the header


def test_diagram_is_the_overview_diagram() -> None:
    overview = (ROOT / "architecture/overview.md").read_text(encoding="utf-8")
    shown = MERMAID.findall(section(README, "How it fits together"))
    assert shown == [MERMAID.findall(overview)[0]]


def test_demo_excerpt_is_from_the_transcript() -> None:
    transcript = (ROOT / "solutions/regulated-chatbot/demo-output.txt").read_text(encoding="utf-8")
    blocks = transcript.split("\n\n")
    excerpt = re.search(r"```\n(.*?)\n```", section(README, "What the demo shows"), re.DOTALL)
    assert excerpt is not None
    requests = excerpt.group(1).split("\n\n")
    assert len(requests) == 2
    for request in requests:
        assert request in blocks, request.splitlines()[0]


def benchmark_rows_by_layer() -> dict[str, str]:
    """Each layer's rows in the benchmarks summary, continuation rows included."""
    text = (ROOT / "benchmarks/README.md").read_text(encoding="utf-8")
    by_layer: dict[str, str] = {}
    layer = ""
    summary = text.split("\n## ")[0]  # the table before the first section
    for cells in table_rows(summary):
        layer = cells[0] or layer
        by_layer[layer] = by_layer.get(layer, "") + " | ".join(cells) + "\n"
    return by_layer


def test_numbers_match_the_benchmarks() -> None:
    published = benchmark_rows_by_layer()
    rows = table_rows(section(README, "Measured numbers"))
    assert rows, "no numbers table"
    layer = ""
    for cells in rows:
        layer = cells[0] or layer
        numbers = NUMBER.findall(cells[1])
        assert numbers, cells
        for number in numbers:
            assert number in published[layer], (layer, number)


def test_layer_table_matches_the_layers_readme() -> None:
    layers = (ROOT / "layers/README.md").read_text(encoding="utf-8")
    expected = [
        (cells[0], cells[1], cells[3].split(" ")[0])
        for cells in table_rows(section(layers, "Layer folders"))
    ]
    shown = [
        (cells[0], re.sub(r"\[(.*?)\]\(.*?\)", r"\1", cells[1]), cells[3].split(" ")[-1])
        for cells in table_rows(section(README, "Layers"))
    ]
    assert shown == expected
