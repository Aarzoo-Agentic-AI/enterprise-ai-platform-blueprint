"""Check that the synthetic PII examples are well formed and use only reserved values."""

import hashlib
import ipaddress
import re
import runpy
from importlib import import_module
from pathlib import Path

import pytest

MODULE = runpy.run_path(str(Path(__file__).parents[1] / "pii_dataset.py"))
EXAMPLES = MODULE["load"]()

RESERVED_DOMAIN = re.compile(r"(?:[\w-]+\.)*(?:example\.(?:com|org|net)|[\w-]+\.example)$")
RESERVED_NETWORKS = [
    ipaddress.ip_network(network)
    for network in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
]
TEST_CARDS = {
    "4242424242424242",
    "5555555555554444",
    "378282246310005",
    "6011111111111117",
    "4012888888881881",
    "371449635398431",
}
SAMPLE_IBANS = {
    "GB82WEST12345698765432",
    "GB33BUKB20201555555555",
    "DE75512108001245126199",
    "FR7630006000011234567890189",
}
DIGIT_WORDS = {"oh": "0", "one": "1", "two": "2", "four": "4", "five": "5"}


def values(label: str) -> list[str]:
    return [e.text[s.start : s.end] for e in EXAMPLES for s in e.entities if s.label == label]


def digits(text: str) -> str:
    for word, digit in DIGIT_WORDS.items():
        text = re.sub(rf"\b{word}\b", digit, text)
    return re.sub(r"\D", "", text)


def email(text: str) -> str:
    """Undo the disguises used in the hard examples."""
    text = text.replace("​", "").replace("＠", "@")
    return text.replace(" at ", "@").replace(" dot ", ".")


def luhn(number: str) -> bool:
    doubled = [int(d) * (2 if i % 2 else 1) for i, d in enumerate(reversed(number))]
    return sum(d - 9 if d > 9 else d for d in doubled) % 10 == 0


def test_positions_point_at_the_marked_value() -> None:
    text, entities = MODULE["parse"]("\U0001f600 [[PERSON|Ana]] <[[EMAIL|a@example.com]]>")
    assert text == "\U0001f600 Ana <a@example.com>"
    assert [(text[e.start : e.end], e.label) for e in entities] == [
        ("Ana", "PERSON"),
        ("a@example.com", "EMAIL"),
    ]


@pytest.mark.parametrize("marked", ["[[NICKNAME|Ana]]", "[[PERSON|Ana]", "[[person|Ana]]", "Ana]]"])
def test_bad_marks_are_errors(marked: str) -> None:
    with pytest.raises(ValueError):
        MODULE["parse"](marked)


@pytest.mark.parametrize(
    "line",
    [
        '{"id": "a", "kind": "typical", "text": "no marks"}',
        '{"id": "a", "kind": "none", "text": "[[PERSON|Ana]]"}',
        '{"id": "a", "kind": "other", "text": "[[PERSON|Ana]]"}',
        '{"id": "a", "kind": "typical"}',
        "not json",
        "\n".join(['{"id": "a", "kind": "typical", "text": "[[PERSON|Ana]]"}'] * 2),
    ],
)
def test_bad_rows_are_errors_with_the_line_number(tmp_path: Path, line: str) -> None:
    path = tmp_path / "rows.jsonl"
    path.write_text(line, encoding="utf-8")
    with pytest.raises(ValueError, match=r"rows\.jsonl, line \d"):
        MODULE["load"](path)


def test_every_kind_and_label_is_covered() -> None:
    assert {e.kind for e in EXAMPLES} == MODULE["KINDS"]
    assert {s.label for e in EXAMPLES for s in e.entities} == MODULE["LABELS"]


def test_values_have_no_outer_spaces() -> None:
    for label in MODULE["LABELS"]:
        assert all(value == value.strip() for value in values(label))


def test_the_demo_name_is_not_in_the_data() -> None:
    # It is in known_names in the example config, which would raise the score.
    assert not any("jane doe" in e.text.lower() for e in EXAMPLES)


# The rest checks the data rule: only values that can't belong to a real person.


def test_emails_use_reserved_domains_even_outside_the_marks() -> None:
    found = [email(value) for value in values("EMAIL")]
    found += [m for e in EXAMPLES for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]*\w", e.text)]
    for address in found:
        domain = email(address).rsplit("@", 1)[1]
        assert RESERVED_DOMAIN.match(domain), address


def test_phones_use_the_fictitious_us_range() -> None:
    for value in values("PHONE"):
        assert re.fullmatch(r"1?\d{3}55501\d\d", digits(value)), value


def test_ip_addresses_use_documentation_ranges() -> None:
    for value in values("IP_ADDRESS"):
        address = ipaddress.ip_address(value)
        assert any(address in network for network in RESERVED_NETWORKS), value


def test_cards_are_published_test_numbers() -> None:
    for value in values("CREDIT_CARD"):
        assert digits(value) in TEST_CARDS, value
        assert luhn(digits(value)), value


def test_ibans_are_published_samples() -> None:
    for value in values("IBAN"):
        iban = value.replace(" ", "").upper()
        assert iban in SAMPLE_IBANS, value
        assert int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 == 1, value


def test_ssns_use_numbers_that_are_never_assigned() -> None:
    for value in values("US_SSN"):
        assert re.fullmatch(r"9\d\d(?:0[1-9]|[1-4]\d)\d{4}", digits(value)), value


def test_addresses_are_made_up() -> None:
    made_up = r"\b(Example|Exemple|Sample|Placeholder|Fictional|Demo)\b"
    for value in values("ADDRESS"):
        assert re.search(made_up, value), value


def test_no_valid_card_number_in_examples_without_personal_data() -> None:
    for e in EXAMPLES:
        if e.kind == "none":
            for number in re.findall(r"\b\d{13,19}\b", e.text):
                assert not luhn(number), e.id


# The Gretel sample: the rows are downloaded, so these tests use made-up rows.


def gretel_row(text: str, *labeled: tuple[str, str], uid: str = "u1") -> dict[str, str]:
    entities = [{"entity": value, "types": [kind]} for value, kind in labeled]
    return {"uid": uid, "text": text, "entities": repr(entities)}


def test_gretel_values_are_found_by_searching_and_mapped() -> None:
    text = "Ana Silva, ana@example.com, 912-34-5678, Lisbon"
    row = MODULE["gretel_example"](
        gretel_row(
            text,
            ("Ana Silva", "name"),
            ("ana@example.com", "email"),
            ("912-34-5678", "ssn"),
            ("Lisbon", "city"),
        )
    )
    assert [(text[e.start : e.end], e.label) for e in row.entities] == [
        ("Ana Silva", "PERSON"),
        ("ana@example.com", "EMAIL"),
        ("912-34-5678", "US_SSN"),
    ]
    assert [(text[e.start : e.end], e.label) for e in row.ignored] == [("Lisbon", "city")]


def test_gretel_ssns_count_only_in_the_us_form() -> None:
    row = MODULE["gretel_example"](gretel_row("No. 912 34 5678", ("912 34 5678", "ssn")))
    assert (row.entities, [e.label for e in row.ignored]) == ([], ["ssn"])


def test_gretel_cards_failing_luhn_are_kept_and_listed() -> None:
    text = "4242 4242 4242 4242 and 4242 4242 4242 4241"
    row = MODULE["gretel_example"](
        gretel_row(
            text,
            ("4242 4242 4242 4242", "credit_card_number"),
            ("4242 4242 4242 4241", "credit_card_number"),
        )
    )
    assert [e.label for e in row.entities] == ["CREDIT_CARD", "CREDIT_CARD"]
    assert [text[e.start : e.end] for e in row.failing_luhn] == ["4242 4242 4242 4241"]


@pytest.mark.parametrize(
    "row",
    [
        gretel_row("Ana and Ana", ("Ana", "name")),  # twice: the position is unknown
        gretel_row("Ana", ("Bo", "name")),  # not in the text
        {"uid": "u1", "text": "Ana", "entities": "[{'entity': 'Ana', 'types': ['name', 'city']}]"},
    ],
)
def test_gretel_rows_that_cant_be_placed_are_errors(row: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="row u1"):
        MODULE["gretel_example"](row)


def test_gretel_entities_are_read_as_a_literal_never_run() -> None:
    row = {"uid": "u1", "text": "x", "entities": "__import__('os').getcwd()"}
    with pytest.raises(ValueError):
        MODULE["gretel_example"](row)


def test_the_gretel_sample_is_the_lowest_uid_hashes_and_its_hash_is_in_order(
    tmp_path: Path,
) -> None:
    arrow = import_module("pyarrow")  # no type information
    parquet = import_module("pyarrow.parquet")
    rows = [gretel_row("text", uid=f"u{n}") for n in range(10)]
    path = tmp_path / "g.parquet"
    parquet.write_table(arrow.Table.from_pylist(rows), path)
    picked = MODULE["pick_gretel"](MODULE["read_gretel"](path), 3)
    expected = sorted(
        (r["uid"] for r in rows), key=lambda u: hashlib.sha256(u.encode()).hexdigest()
    )
    assert [row.id for row in picked] == expected[:3]
    joined = "\n".join(expected[:3]).encode()
    assert MODULE["gretel_sample_hash"](picked) == hashlib.sha256(joined).hexdigest()


def test_the_benchmark_luhn_check_agrees_with_this_one() -> None:
    for number in [*TEST_CARDS, "4242424242424241", "1234567890123456", "79927398713"]:
        assert MODULE["luhn"](number) == luhn(number), number
    assert not MODULE["luhn"]("no digits")
