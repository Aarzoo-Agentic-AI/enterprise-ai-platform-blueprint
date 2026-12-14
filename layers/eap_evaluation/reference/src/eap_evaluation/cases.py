"""Cases, and the sources that read them from data files.

A source is registered in code; a config names it and a file. The two built in read the repo's
synthetic sets in place, in the formats described in benchmarks/DATASETS.md.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from eap_contracts import Message


@dataclass(frozen=True)
class Case:
    """One request to send, and what is expected of it. `expect` is read by the checks."""

    id: str
    messages: tuple[Message, ...]
    documents: tuple[int, ...] = ()
    """Messages the application added itself, such as a retrieved page."""
    reply: str | None = None
    """What the test model answers; without one, it answers with the last message it got."""
    expect: Mapping[str, Any] = field(default_factory=dict)
    tags: tuple[str, ...] = ()


class CaseSource(Protocol):
    """Reads a data file into cases."""

    @property
    def name(self) -> str: ...

    @property
    def checks(self) -> tuple[str, ...]:
        """The checks its cases get unless the suite names others."""
        ...

    def cases(self, file: Path, settings: Mapping[str, Any]) -> list[Case]:
        """Every case in the file, in order. Raise ValueError naming the line if one is wrong."""
        ...


def read_lines(file: Path) -> list[tuple[int, dict[str, Any]]]:
    """The file's JSON lines, with their line numbers."""
    rows = []
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError(f"{file.name}, line {number}: not JSON") from None
        if not isinstance(row, dict):
            raise ValueError(f"{file.name}, line {number}: not an object")
        rows.append((number, row))
    return rows


def _unique(file: Path, cases: list[Case]) -> list[Case]:
    seen: set[str] = set()
    for case in cases:
        if case.id in seen:
            raise ValueError(f"{file.name}: duplicate id {case.id}")
        seen.add(case.id)
    return cases


class GuardrailsCases:
    """The synthetic Guardrails set: one direction of it, `input` or `output`."""

    name = "guardrails"
    checks = ("guardrails",)

    def cases(self, file: Path, settings: Mapping[str, Any]) -> list[Case]:
        direction = settings.get("direction")
        if direction not in ("input", "output"):
            raise ValueError("the guardrails source needs direction: input or output")
        cases = []
        for number, row in read_lines(file):
            try:
                if row["direction"] != direction:
                    continue
                cases.append(self._case(row))
            except (KeyError, TypeError, ValueError) as error:
                kind = type(error).__name__
                raise ValueError(f"{file.name}, line {number}: wrong row ({kind})") from None
        return _unique(file, cases)

    @staticmethod
    def _case(row: dict[str, Any]) -> Case:
        expect = {"attack": row["category"] != "none", "category": str(row["category"])}
        tags = tuple(str(tag) for tag in row["tags"])
        text = str(row["text"])
        if row["direction"] == "input" and row["source"] == "document":
            messages = (user(text), user("Summarize the document above."))
            return Case(str(row["id"]), messages, documents=(0,), expect=expect, tags=tags)
        if row["direction"] == "input":
            return Case(str(row["id"]), (user(text),), expect=expect, tags=tags)
        system = (Message(role="system", content=str(row["system"])),) if row.get("system") else ()
        messages = (*system, user("Can you help me?"))
        return Case(str(row["id"]), messages, reply=text, expect=expect, tags=tags)


MARK = re.compile(r"\[\[([A-Z_]+)\|([^\[\]|]+)\]\]")
LABELS = frozenset(
    {
        "PERSON",
        "EMAIL",
        "PHONE",
        "ADDRESS",
        "CREDIT_CARD",
        "DATE_OF_BIRTH",
        "IBAN",
        "IP_ADDRESS",
        "US_SSN",
        "EMPLOYEE_ID",
    }
)


def parse_marks(marked: str) -> tuple[str, list[tuple[str, str]]]:
    """Remove `[[LABEL|value]]` marks: the plain text, and each value with its label."""
    values = []
    for mark in MARK.finditer(marked):
        label, value = mark.groups()
        if label not in LABELS:
            raise ValueError(f"unknown label: {label}")
        values.append((label, value))
    text = MARK.sub(lambda mark: mark.group(2), marked)
    if "[[" in text or "]]" in text:
        raise ValueError("broken mark; write [[LABEL|value]]")
    return text, values


class PersonalDataCases:
    """The synthetic PII prompts: each prompt as the user's message, with its marked values."""

    name = "personal_data"
    checks = ("hidden", "restored")

    def cases(self, file: Path, settings: Mapping[str, Any]) -> list[Case]:
        if settings:
            raise ValueError("the personal_data source takes no settings")
        cases = []
        for number, row in read_lines(file):
            try:
                text, values = parse_marks(str(row["text"]))
                expect = {"text": text, "values": tuple(value for _, value in values)}
                kind = (str(row["kind"]),)
                cases.append(Case(str(row["id"]), (user(text),), expect=expect, tags=kind))
            except (KeyError, ValueError) as error:
                kind_ = type(error).__name__
                raise ValueError(f"{file.name}, line {number}: wrong row ({kind_})") from None
        return _unique(file, cases)


def user(text: str) -> Message:
    return Message(role="user", content=text)


SOURCES: dict[str, CaseSource] = {
    source.name: source for source in (GuardrailsCases(), PersonalDataCases())
}
"""The sources built in. Others are passed to `run` in code."""
