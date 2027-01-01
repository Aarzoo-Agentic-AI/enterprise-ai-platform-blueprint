"""The threat model holds every layer's threat notes word for word, each once, with an ID."""

import re
from collections import Counter
from pathlib import Path

GOVERNANCE = Path(__file__).parents[1]
ROOT = GOVERNANCE.parent
MODEL = (GOVERNANCE / "threat-model.md").read_text(encoding="utf-8")
LAYERS = [
    "eap_sanitization",
    "eap_gateway",
    "eap_guardrails",
    "eap_finops",
    "eap_observability",
    "eap_evaluation",
    "eap_tool_gateway",
]
LINK = re.compile(r"^\[[^\]]+\]\(\.\./layers/(eap_\w+)/design\.md#threat-notes\)$")


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def notes(layer: str) -> list[list[str]]:
    design = (ROOT / "layers" / layer / "design.md").read_text(encoding="utf-8")
    section = design.split("\n## Threat notes\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("| ")]
    return [cells(line) for line in lines if not line.startswith("| Threat |")]


def threats() -> list[list[str]]:
    """Rows of the tables under "Threats by target": ID, threat, from, where, mitigation, rest."""
    part = MODEL.split("\n## Threats by target\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in part.splitlines() if re.match(r"^\| [A-Z]+-\d\d ", line)]
    return [cells(line) for line in lines]


def test_every_layer_note_is_in_the_model_word_for_word_once() -> None:
    found = Counter(
        (LINK.match(row[2]).group(1), row[1], *row[3:])  # type: ignore[union-attr]
        for row in threats()
        if row[2] != "Platform"
    )
    wanted = Counter((layer, *note) for layer in LAYERS for note in notes(layer))
    assert sum(wanted.values()) == 89
    assert found == wanted, {
        "missing or changed": wanted - found,
        "not in a design": found - wanted,
    }


def test_each_row_has_six_cells_and_a_known_source() -> None:
    for row in threats():
        assert len(row) == 6, row
        assert row[2] == "Platform" or LINK.match(row[2]), row
        assert all(row), row


def test_ids_are_unique_and_numbered_in_order_within_each_group() -> None:
    ids = [row[0] for row in threats()]
    assert len(ids) == len(set(ids))
    numbers: dict[str, list[int]] = {}
    for prefix, number in (identifier.split("-") for identifier in ids):
        numbers.setdefault(prefix, []).append(int(number))
    assert all(found == list(range(1, len(found) + 1)) for found in numbers.values()), numbers


def test_the_top_risks_name_ids_that_exist_in_the_group_they_link() -> None:
    top = MODEL.split("\n## The risks that matter most\n", 1)[1].split("\n## ", 1)[0]
    named = re.findall(r"\[([A-Z]+-\d\d)\]\(#([\w-]+)\)", top)
    assert len(named) >= 7
    groups = re.split(r"\n### ", MODEL.split("\n## Threats by target\n", 1)[1])[1:]
    where = {
        row_id: re.sub(r"[^\w -]", "", group.splitlines()[0]).lower().replace(" ", "-")
        for group in groups
        for row_id in re.findall(r"^\| ([A-Z]+-\d\d) ", group, re.MULTILINE)
    }
    for row_id, anchor in named:
        assert where[row_id] == anchor, (row_id, anchor)


def test_the_design_notes_point_here() -> None:
    for layer in LAYERS:
        design = (ROOT / "layers" / layer / "design.md").read_text(encoding="utf-8")
        section = design.split("\n## Threat notes\n", 1)[1]
        assert "(../../governance/threat-model.md)" in section.split("\n|", 1)[0], layer
