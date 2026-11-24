"""Load the synthetic PII examples in data/pii_synthetic.jsonl.

Personal data is marked in the text as [[LABEL|value]], so a person can read and edit the file.
Loading removes the marks and returns exact positions.

Uses only the Python standard library.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import NamedTuple

DATA = Path(__file__).resolve().parent / "data" / "pii_synthetic.jsonl"

KINDS = {"typical", "structured", "hard", "language", "none"}
LABELS = {
    "ADDRESS",
    "CREDIT_CARD",
    "DATE_OF_BIRTH",
    "EMAIL",
    "EMPLOYEE_ID",
    "IBAN",
    "IP_ADDRESS",
    "PERSON",
    "PHONE",
    "US_SSN",
}

MARK = re.compile(r"\[\[([A-Z_]+)\|([^\[\]|]+)\]\]")


class Entity(NamedTuple):
    start: int  # Python string positions
    end: int
    label: str


class Example(NamedTuple):
    id: str
    kind: str
    text: str
    entities: list[Entity]


def parse(marked: str) -> tuple[str, list[Entity]]:
    """Remove the marks and return the plain text with the position of each value."""
    text = ""
    entities = []
    last = 0
    for mark in MARK.finditer(marked):
        label, value = mark.groups()
        if label not in LABELS:
            raise ValueError(f"unknown label: {label}")
        text += marked[last : mark.start()]
        entities.append(Entity(len(text), len(text) + len(value), label))
        text += value
        last = mark.end()
    text += marked[last:]
    if "[[" in text or "]]" in text:
        raise ValueError("broken mark; write [[LABEL|value]]")
    return text, entities


def load(path: Path = DATA) -> list[Example]:
    examples = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            row = json.loads(line)
            text, entities = parse(row["text"])
            if row["kind"] not in KINDS:
                raise ValueError(f"unknown kind: {row['kind']}")
            if row["id"] in seen:
                raise ValueError(f"duplicate id: {row['id']}")
            if (row["kind"] == "none") != (not entities):
                raise ValueError("only kind 'none' may have no marks, and it must have none")
        except (KeyError, ValueError) as error:
            raise ValueError(f"{path.name}, line {number}: {error}") from error
        seen.add(row["id"])
        examples.append(Example(row["id"], row["kind"], text, entities))
    return examples
