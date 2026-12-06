"""Load the PII examples for the sanitization benchmark.

- `load()`: the synthetic set in data/pii_synthetic.jsonl. Personal data is marked in the text
  as [[LABEL|value]], so a person can read and edit the file. Loading removes the marks and
  returns exact positions.
- `gretel_sample()`: 300 rows of the public Gretel PII masking dataset. The file isn't stored
  in this repo: it is downloaded once from a fixed commit into benchmarks/.cache/, and its
  SHA-256 is checked. Reading it needs pyarrow, a dev dependency.

See DATASETS.md for how both were made and their limits.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import urllib.request
from collections.abc import Iterable
from importlib import import_module
from pathlib import Path
from typing import Any, NamedTuple

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "pii_synthetic.jsonl"
CACHE = HERE / ".cache"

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


# The Gretel PII masking dataset (English), pinned to one commit. See DATASETS.md.
GRETEL_COMMIT = "e06eb1499ca8d54470f085021cd8e54f9efac7fd"
GRETEL_URL = (
    "https://huggingface.co/datasets/gretelai/gretel-pii-masking-en-v1/resolve/"
    f"{GRETEL_COMMIT}/data/test-00000-of-00001.parquet"
)
GRETEL_SHA256 = "c89a6bffa838edb0f2fc6686bf35da4930944519ac97308b0b6e32298594b5b1"
GRETEL_SAMPLE_SIZE = 300
# SHA-256 of the sample's `uid` values, in sample order, joined by line breaks.
GRETEL_SAMPLE_SHA256 = "802448c7c9c20c08c678d0f05a4590d80115d7a4da8b6203e436535dba84facf"

# The label mapping in DATASETS.md. Every other dataset label is ignored: a finding on it
# counts neither for nor against a detector.
GRETEL_LABELS = {
    "name": "PERSON",
    "first_name": "PERSON",
    "last_name": "PERSON",
    "email": "EMAIL",
    "phone_number": "PHONE",
    "address": "ADDRESS",
    "street_address": "ADDRESS",
    "credit_card_number": "CREDIT_CARD",
    "ssn": "US_SSN",  # only in the form 123-45-6789; see `gretel_entity`
    "ipv4": "IP_ADDRESS",
    "ipv6": "IP_ADDRESS",
    "date_of_birth": "DATE_OF_BIRTH",
}
_US_SSN = re.compile(r"^[0-9]{3}-[0-9]{2}-[0-9]{4}$")


class PublicExample(NamedTuple):
    id: str
    text: str
    entities: list[Entity]  # labeled values with a label of this repo
    ignored: list[Entity]  # other labeled values, with the dataset's label
    failing_luhn: list[Entity]  # card numbers among `entities` that fail the Luhn check


def gretel_sample(cache: Path = CACHE) -> list[PublicExample]:
    """The fixed sample of 300 rows. Downloads the file once."""
    sample = pick_gretel(read_gretel(download_gretel(cache)), GRETEL_SAMPLE_SIZE)
    if gretel_sample_hash(sample) != GRETEL_SAMPLE_SHA256:
        raise ValueError("the Gretel sample differs from the one in DATASETS.md")
    return sample


def download_gretel(cache: Path = CACHE) -> Path:
    path = cache / f"gretel-{GRETEL_COMMIT[:12]}.parquet"
    if path.exists() and _sha256(path) == GRETEL_SHA256:
        return path
    cache.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with urllib.request.urlopen(GRETEL_URL, timeout=60) as response, part.open("wb") as file:  # noqa: S310
        while chunk := response.read(1 << 20):
            file.write(chunk)
    if _sha256(part) != GRETEL_SHA256:
        part.unlink()
        raise ValueError("the downloaded Gretel file has a different SHA-256 than DATASETS.md")
    part.replace(path)
    return path


def read_gretel(path: Path) -> list[PublicExample]:
    parquet = import_module("pyarrow.parquet")  # a dev dependency, needed only here; no types
    rows: list[dict[str, Any]] = parquet.read_table(
        path, columns=["uid", "text", "entities"]
    ).to_pylist()
    return [gretel_example(row) for row in rows]


def gretel_example(row: dict[str, Any]) -> PublicExample:
    """One row. Labels hold text only, so each value is found by searching the row's text."""
    text: str = row["text"]
    # The `entities` column is a Python literal, such as "[{'entity': ..., 'types': [...]}]".
    labeled = ast.literal_eval(row["entities"])
    entities: list[Entity] = []
    ignored: list[Entity] = []
    failing: list[Entity] = []
    for item in labeled:
        value, types = item["entity"], item["types"]
        if len(types) != 1:
            raise ValueError(f"row {row['uid']}: a value with {len(types)} types")
        if text.count(value) != 1:
            raise ValueError(f"row {row['uid']}: a labeled value isn't in the text exactly once")
        start = text.index(value)
        entity = gretel_entity(start, value, types[0])
        if entity.label == types[0]:
            ignored.append(entity)
            continue
        entities.append(entity)
        if entity.label == "CREDIT_CARD" and not luhn(value):
            failing.append(entity)
    return PublicExample(row["uid"], text, entities, ignored, failing)


def gretel_entity(start: int, value: str, kind: str) -> Entity:
    """The value with this repo's label, or with the dataset's label if it is ignored."""
    label = GRETEL_LABELS.get(kind, kind)
    if label == "US_SSN" and not _US_SSN.match(value):
        label = kind
    return Entity(start, start + len(value), label)


def luhn(value: str) -> bool:
    digits = [int(char) for char in value if char.isdigit()]
    total = sum(digits[-1::-2]) + sum(sum(divmod(2 * d, 10)) for d in digits[-2::-2])
    return bool(digits) and total % 10 == 0


def pick_gretel(rows: Iterable[PublicExample], size: int) -> list[PublicExample]:
    """The rows with the lowest SHA-256 of their `uid`, so nobody picks them by hand."""
    return sorted(rows, key=lambda row: hashlib.sha256(row.id.encode()).hexdigest())[:size]


def gretel_sample_hash(rows: Iterable[PublicExample]) -> str:
    return hashlib.sha256("\n".join(row.id for row in rows).encode()).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()
