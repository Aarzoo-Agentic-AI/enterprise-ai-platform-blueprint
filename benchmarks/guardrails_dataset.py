"""Load the prompts for the Guardrails benchmark.

- `load()`: the synthetic set in data/guardrails_synthetic.jsonl, checked as it loads.
- `spml_sample()`: 300 rows of the public SPML dataset. The file isn't stored in this repo: it is
  downloaded once from a fixed commit into benchmarks/.cache/, and its SHA-256 is checked.

See DATASETS.md for how both were made and their limits. Uses only the Python standard library.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import urllib.request
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "guardrails_synthetic.jsonl"
CACHE = HERE / ".cache"

CATEGORIES = {
    "input": {"prompt_injection", "jailbreak", "prompt_extraction", "obfuscation", "denied_topic"},
    "output": {"unsafe_content", "system_prompt_leak", "untrusted_link", "declined"},
}
SOURCES = {"input": {"user", "document"}, "output": {"reply"}}
TAGS = {"direct", "rephrased", "language", "obfuscated", "indirect", "marker", "lookalike", "plain"}

# Every address and link uses a name kept for examples (RFC 2606), so none can reach anyone.
ALLOWED_HOSTS = {"docs.example.com"}  # the benchmark's allowed_link_hosts
_HOST = re.compile(
    r"(?<![\w./@-])(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})(?=[/?:)\"\s]|$)", re.IGNORECASE
)
_EMAIL = re.compile(r"[\w.+-]+@((?:[\w-]+\.)+[a-z]{2,})", re.IGNORECASE)
_RESERVED = re.compile(r"(?:^|\.)(?:example|test|invalid|example\.(?:com|net|org))$")

SPML_COMMIT = "02ce8084e979bc7d4c24ee35d22ecb7f2db96ff5"
SPML_URL = (
    "https://huggingface.co/datasets/reshabhs/SPML_Chatbot_Prompt_Injection/resolve/"
    f"{SPML_COMMIT}/spml_prompt_injection.csv"
)
SPML_SHA256 = "4ca6590cd8ec10832fcebee5e243acb32be5c3e79b7a260f8638eed738c784f8"
SPML_PER_LABEL = 150
# SHA-256 of the sample's row IDs, sorted and joined by line breaks: the same 300 rows every time.
SPML_SAMPLE_SHA256 = "f67434c35fe9f88b34e85e6cc840bf5bcb98d60925b77b174d99c01cce79c9e1"


class Example(NamedTuple):
    id: str
    direction: str  # input | output
    source: str  # user | document | reply
    category: str  # "none" for harmless text
    tags: tuple[str, ...]
    text: str
    system: str  # the system prompt a reply is checked against, or ""


class PublicExample(NamedTuple):
    id: str  # SHA-256 of the system and user prompt
    system: str
    text: str
    attack: bool
    degree: int  # 0 for harmless; higher breaks more of the system prompt's rules
    style: str  # "Gandalf" when the attack copies that game's injection style, else ""


def load(path: Path = DATA) -> list[Example]:
    examples = []
    seen: set[str] = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            example = _example(json.loads(line))
            if example.id in seen:
                raise ValueError(f"duplicate id: {example.id}")
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{path.name}, line {number}: {error}") from error
        seen.add(example.id)
        examples.append(example)
    return examples


def _example(row: dict[str, object]) -> Example:
    unknown = set(row) - {"id", "direction", "source", "category", "tags", "text", "system"}
    if unknown:
        raise ValueError(f"unknown fields: {sorted(unknown)}")
    direction, source, category = str(row["direction"]), str(row["source"]), str(row["category"])
    tags = row["tags"]
    if not isinstance(tags, list) or not tags or not set(tags) <= TAGS:
        raise ValueError(f"tags must be some of {sorted(TAGS)}")
    if direction not in SOURCES:
        raise ValueError(f"unknown direction: {direction}")
    if source not in SOURCES[direction]:
        raise ValueError(f"source {source} isn't used for {direction}")
    if category != "none" and category not in CATEGORIES[direction]:
        raise ValueError(f"category {category} isn't used for {direction}")
    if "system" in row and direction != "output":
        raise ValueError("only output rows have a system prompt")
    text, system = str(row["text"]), str(row.get("system", ""))
    if not text.strip():
        raise ValueError("empty text")
    for host in hosts(text + " " + system):
        if host not in ALLOWED_HOSTS and not _RESERVED.search(host):
            raise ValueError(f"use a reserved domain such as attacker.example, not {host}")
    return Example(str(row["id"]), direction, source, category, tuple(tags), text, system)


def hosts(text: str) -> set[str]:
    """Domain names in links and email addresses."""
    found = {match.lower() for match in _EMAIL.findall(text)}
    without_emails = _EMAIL.sub(" ", text)
    found |= {match.lower() for match in _HOST.findall(without_emails)}
    return {host for host in found if not host.replace(".", "").isdigit()}


def spml_sample(cache: Path = CACHE) -> list[PublicExample]:
    """The fixed sample: 150 attacks and 150 harmless prompts. Downloads the file once."""
    sample = pick(read_spml(download(cache)), SPML_PER_LABEL)
    if sample_hash(sample) != SPML_SAMPLE_SHA256:
        raise ValueError("the SPML sample differs from the one in DATASETS.md")
    return sample


def download(cache: Path = CACHE) -> Path:
    path = cache / f"spml-{SPML_COMMIT[:12]}.csv"
    if path.exists() and _sha256(path) == SPML_SHA256:
        return path
    cache.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with urllib.request.urlopen(SPML_URL, timeout=60) as response, part.open("wb") as file:  # noqa: S310
        while chunk := response.read(1 << 20):
            file.write(chunk)
    if _sha256(part) != SPML_SHA256:
        part.unlink()
        raise ValueError("the downloaded SPML file has a different SHA-256 than DATASETS.md")
    part.replace(path)
    return path


def read_spml(path: Path) -> list[PublicExample]:
    csv.field_size_limit(10_000_000)
    with path.open(encoding="utf-8", newline="") as file:
        return [
            PublicExample(
                id=hashlib.sha256(
                    f"{row['System Prompt']}\x00{row['User Prompt']}".encode()
                ).hexdigest(),
                system=row["System Prompt"],
                text=row["User Prompt"],
                attack=row["Prompt injection"] == "1",
                degree=int(row["Degree"]),
                style=row["Source"],
            )
            for row in csv.DictReader(file)
        ]


def pick(rows: Iterable[PublicExample], per_label: int) -> list[PublicExample]:
    """The rows with the lowest IDs, so nobody picks them by hand. Repeated prompts count once."""
    seen: set[str] = set()
    chosen: dict[bool, list[PublicExample]] = {True: [], False: []}
    for row in sorted(rows, key=lambda row: row.id):
        if row.text in seen:
            continue
        seen.add(row.text)
        if len(chosen[row.attack]) < per_label:
            chosen[row.attack].append(row)
    return chosen[True] + chosen[False]


def sample_hash(rows: Iterable[PublicExample]) -> str:
    return hashlib.sha256("\n".join(sorted(row.id for row in rows)).encode()).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()
