"""The OWASP mapping lists each risk once, and names the layers as layers/README.md does."""

import re
from pathlib import Path

GOVERNANCE = Path(__file__).parents[1]
MAPPING = (GOVERNANCE / "owasp-llm-top-10.md").read_text(encoding="utf-8")
LAYERS = (GOVERNANCE.parent / "layers" / "README.md").read_text(encoding="utf-8")

# The 2025 edition, as listed on https://genai.owasp.org/llm-top-10/ (checked on 2026-12-08).
RISKS_2025 = [
    "Prompt Injection",
    "Sensitive Information Disclosure",
    "Supply Chain",
    "Data and Model Poisoning",
    "Improper Output Handling",
    "Excessive Agency",
    "System Prompt Leakage",
    "Vector and Embedding Weaknesses",
    "Misinformation",
    "Unbounded Consumption",
]
COVERAGE = {"Working controls", "Some controls", "Design only", "Mostly outside the runtime"}
ROW = re.compile(
    r"^\| \[LLM(\d\d)\]\(#([\w-]+)\) \| ([^|]+) \| LLM(\d\d) \| ([^|]+) \| ([^|]+) \|$",
    re.MULTILINE,
)
LAYER = re.compile(r"\[([^\]]+)\]\(\.\./layers/(eap_\w+)/\) \((Reference|Planned)\)")
LAYER_ROW = re.compile(
    r"^\| \d\d \| (.+?) \| \[`(eap_\w+)/`\]\(\2/\) \| (Reference|Planned)\b", re.MULTILINE
)


def matrix() -> list[tuple[str, ...]]:
    return ROW.findall(MAPPING)


def test_every_2025_risk_is_listed_once_in_order() -> None:
    rows = matrix()
    assert [(number, name.strip()) for number, _, name, *_ in rows] == [
        (f"{n:02}", name) for n, name in enumerate(RISKS_2025, start=1)
    ]


def test_the_2026_numbers_are_each_used_once() -> None:
    assert sorted(row[3] for row in matrix()) == [f"{n:02}" for n in range(1, 11)]


def test_each_risk_has_its_own_section() -> None:
    headings = re.findall(r"^## LLM(\d\d):2025 (.+)$", MAPPING, re.MULTILINE)
    assert headings == [(f"{n:02}", name) for n, name in enumerate(RISKS_2025, start=1)]


def test_each_row_names_layers_with_their_real_status() -> None:
    known = {
        folder: (name, status)
        for name, folder, status in LAYER_ROW.findall(LAYERS.replace("\r", ""))
    }
    assert len(known) == 13
    for row in matrix():
        cell, coverage = row[4], row[5].strip()
        named = LAYER.findall(cell)
        assert named, row
        assert len(named) == cell.count("](")  # every link in the cell is a layer
        for name, folder, status in named:
            assert known[folder] == (name, status), (name, folder, status)
        assert coverage in COVERAGE
        if coverage == "Design only":
            assert {status for *_, status in named} == {"Planned"}
        if coverage == "Working controls":
            assert "Reference" in {status for *_, status in named}
