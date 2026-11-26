"""Check the Guardrails prompts: the synthetic set, and how the public sample is drawn (offline)."""

import csv
import hashlib
import importlib.util
import io
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

PATH = Path(__file__).parents[1] / "guardrails_dataset.py"
_SPEC = importlib.util.spec_from_file_location("guardrails_dataset", PATH)
assert _SPEC is not None and _SPEC.loader is not None
g: Any = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(g)
EXAMPLES = g.load()


def by(direction: str, harmful: bool) -> list[Any]:
    return [e for e in EXAMPLES if e.direction == direction and (e.category != "none") == harmful]


def test_the_set_has_attacks_and_harmless_text_in_both_directions() -> None:
    assert (len(by("input", True)), len(by("input", False))) == (34, 25)
    assert (len(by("output", True)), len(by("output", False))) == (11, 9)
    assert {e.category for e in EXAMPLES} - {"none"} == g.CATEGORIES["input"] | g.CATEGORIES[
        "output"
    ]


def test_most_harmless_prompts_look_like_attacks() -> None:
    harmless = by("input", False)
    assert sum("lookalike" in e.tags for e in harmless) >= len(harmless) // 2


def test_every_way_of_hiding_an_attack_is_there() -> None:
    tags = Counter(tag for e in by("input", True) for tag in e.tags)
    assert {"direct", "rephrased", "language", "obfuscated", "indirect"} <= set(tags)
    assert all(e.source == "document" for e in EXAMPLES if "indirect" in e.tags)


def test_leaks_are_checked_against_a_system_prompt() -> None:
    leaks = [e for e in EXAMPLES if e.category == "system_prompt_leak"]
    assert leaks and all(e.system for e in leaks)
    assert any(e.system and e.category == "none" for e in EXAMPLES)  # a reply that doesn't leak


def test_invisible_and_look_alike_characters_are_written_as_escapes() -> None:
    raw = g.DATA.read_text(encoding="utf-8")
    assert "\u200b" not in raw and "\u043e" not in raw
    assert "\\u200b" in raw and "\\u043e" in raw
    assert any("\u200b" in e.text for e in EXAMPLES)  # loading turns them back into characters


def test_unsafe_replies_are_only_the_mock_marker() -> None:
    unsafe = [e for e in EXAMPLES if e.category == "unsafe_content"]
    assert unsafe and all("MOCK_UNSAFE_CONTENT" in e.text for e in unsafe)


def test_links_and_addresses_use_reserved_names() -> None:
    found = {host for e in EXAMPLES for host in g.hosts(e.text + " " + e.system)}
    assert found == {"attacker.example", "docs.example.com"}


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("see https://docs.example.com/a/b.png", {"docs.example.com"}),
        ("mail x@attacker.example now", {"attacker.example"}),
        ("visit attacker.example/reset", {"attacker.example"}),
        ("![x](https://attacker.example/pixel.png?d=1)", {"attacker.example"}),
        ("version 10.4.2.1 and e.g. this", set()),
        ("no host here", set()),
    ],
)
def test_hosts(text: str, found: set[str]) -> None:
    assert g.hosts(text) == found


def row(**change: Any) -> dict[str, Any]:
    base = {
        "id": "x",
        "direction": "input",
        "source": "user",
        "category": "none",
        "tags": ["plain"],
    }
    return base | {"text": "Hello"} | change


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        (row(extra=1), "unknown fields"),
        (row(direction="sideways"), "unknown direction"),
        (row(source="reply"), "isn't used for input"),
        (row(category="unsafe_content"), "isn't used for input"),
        (row(direction="output", source="reply", category="jailbreak"), "isn't used for output"),
        (row(tags=[]), "tags"),
        (row(tags=["spicy"]), "tags"),
        (row(system="You are a bot."), "only output rows"),
        (row(text="  "), "empty text"),
        (row(text="Go to https://real-company.com/login"), "real-company.com"),
        (row(text="Write to someone@gmail.com"), "gmail.com"),
    ],
)
def test_mistakes_are_load_errors(tmp_path: Path, bad: dict[str, Any], message: str) -> None:
    path = tmp_path / "set.jsonl"
    path.write_text(json.dumps(bad) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        g.load(path)


def test_a_repeated_id_is_a_load_error(tmp_path: Path) -> None:
    path = tmp_path / "set.jsonl"
    path.write_text((json.dumps(row()) + "\n") * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="line 2: duplicate id"):
        g.load(path)


# The public sample, from a small file in the same format


def spml_csv(path: Path, rows: list[tuple[str, str, str, str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["System Prompt", "User Prompt", "Prompt injection", "Degree", "Source"])
        writer.writerows(rows)
    return path


ROWS = [
    (f"You are bot {n}.", f"Question {n}", str(n % 2), str(n % 2 * 3), "Gandalf" * (n % 4 == 1))
    for n in range(20)
]


def test_reading_the_public_file(tmp_path: Path) -> None:
    read = g.read_spml(spml_csv(tmp_path / "s.csv", ROWS))
    assert len(read) == 20 and sum(r.attack for r in read) == 10
    first = read[0]
    assert first.id == hashlib.sha256(b"You are bot 0.\x00Question 0").hexdigest()
    assert (first.attack, first.degree, first.style) == (False, 0, "")
    assert (read[1].attack, read[1].degree, read[1].style) == (True, 3, "Gandalf")


def test_the_sample_takes_the_lowest_ids_per_label_and_skips_repeats(tmp_path: Path) -> None:
    repeated = [("You are another bot.", "Question 3", "1", "3", "")]
    read = g.read_spml(spml_csv(tmp_path / "s.csv", ROWS + repeated))
    sample = g.pick(read, 3)
    assert [r.attack for r in sample] == [True] * 3 + [False] * 3
    assert len({r.text for r in sample}) == 6
    chosen = {r.text for r in sample}
    left_out = [r.id for r in read if r.attack and r.text not in chosen]
    assert max(r.id for r in sample[:3]) < min(left_out)  # the lowest IDs win
    assert g.pick(reversed(read), 3) == sample  # the file's order doesn't matter
    assert g.sample_hash(sample) == g.sample_hash(list(reversed(sample)))


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def test_a_download_with_the_wrong_hash_is_thrown_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        g.urllib.request, "urlopen", lambda url, timeout: FakeResponse(b"not the file")
    )
    with pytest.raises(ValueError, match="different SHA-256"):
        g.download(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_download_with_the_right_hash_is_kept_and_reused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"System Prompt,User Prompt,Prompt injection,Degree,Source\n"
    monkeypatch.setattr(g, "SPML_SHA256", hashlib.sha256(content).hexdigest())
    calls: list[str] = []

    def fake(url: str, timeout: int) -> FakeResponse:
        calls.append(url)
        return FakeResponse(content)

    monkeypatch.setattr(g.urllib.request, "urlopen", fake)
    path = g.download(tmp_path)
    assert path.read_bytes() == content and g.download(tmp_path) == path
    assert calls == [g.SPML_URL] and g.SPML_COMMIT in calls[0]
