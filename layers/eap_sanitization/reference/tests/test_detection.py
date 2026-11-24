import asyncio
import runpy
import time
from pathlib import Path

import pytest
from pydantic import ValidationError

from eap_sanitization import RegexDetector, Selected, Span, TextTooLong, find, merge

EXAMPLES = Path(__file__).parents[1] / "examples"
EmployeeIdDetector = runpy.run_path(str(EXAMPLES / "employee_id.py"))["EmployeeIdDetector"]


def detect(text: str, detector: object = None) -> list[tuple[str, str]]:
    detector = detector or RegexDetector()
    spans = asyncio.run(find(text, [Selected(detector)]))  # type: ignore[arg-type]
    return [(span.label, text[span.start : span.end]) for span in spans]


class Fixed:
    def __init__(self, *spans: Span) -> None:
        self.spans = list(spans)

    async def detect(self, text: str) -> list[Span]:
        return self.spans


class Broken:
    async def detect(self, text: str) -> list[Span]:
        raise RuntimeError("service down")


# --- The regex detector: what it finds ---


@pytest.mark.parametrize(
    ("label", "value"),
    [
        ("EMAIL", "first.last+tag@mail.example.com"),
        ("EMAIL", "rené@example.org"),
        ("PHONE", "212-555-0110"),
        ("PHONE", "(212) 555-0110"),
        ("PHONE", "1 212 555 0110"),
        ("PHONE", "+12125550110"),
        ("PHONE", "+1 (212) 555-0110"),
        ("US_SSN", "900-12-3456"),
        ("US_SSN", "900 12 3456"),
        ("IP_ADDRESS", "192.0.2.255"),
        ("IP_ADDRESS", "2001:db8::1"),
        ("IP_ADDRESS", "2001:db8:0:0:0:0:0:1"),
        ("CREDIT_CARD", "4242424242424242"),
        ("CREDIT_CARD", "3782 822463 10005"),
        ("CREDIT_CARD", "5555-5555-5555-4444"),
        ("IBAN", "DE75512108001245126199"),
        ("IBAN", "GB82 WEST 1234 5698 7654 32"),
    ],
)
@pytest.mark.parametrize(
    "around", ["{}", "Use {} today.", "({})", '{{"v": "{}"}}', "a,{},b", "{}\n"]
)
def test_finds_the_whole_value(label: str, value: str, around: str) -> None:
    assert detect(around.format(value)) == [(label, value)]


@pytest.mark.parametrize(
    "text",
    [
        "Order 4242424242424241 is late",  # fails the Luhn check
        "1234567812345670 starts like no payment card",
        "The IBAN DE75512108001245126198 is wrong",  # fails mod 97
        "DE75 5121, 0800 1245 1261 99",  # two lists, not one number
        "AB12 100000000000083 passes mod 97 but has no country",
        "Version 1.2.3.4.5 and 256.1.1.1",
        "Meet at 10:30 or 10:30:22, not 25:00",
        "std::vector, ratio 3:4:5",
        "000-12-3456, 666-12-3456, 900-00-3456, 900-12-0000",
        "Call extension 5550110 or 12-555-0110",
        "user@localhost and @handle",
        "The invoice date is 2026-01-31",
        "I'm happy to help. I am Not sure. My name is unknown.",
        "ABC1234567890123456789012345678901234567890",
        "x4242424242424242 and 4242424242424242x",
    ],
)
def test_ignores_similar_text(text: str) -> None:
    assert detect(text) == []


@pytest.mark.parametrize(
    "date",
    ["1990-01-31", "31/01/1990", "31.1.90", "31 January 1990", "Jan 31st, 1990", "1st of May 1990"],
)
@pytest.mark.parametrize("cue", ["DOB: {}", "born on {}", "My date of birth is {}", '"dob": "{}"'])
def test_finds_a_date_of_birth_only_after_a_cue(cue: str, date: str) -> None:
    assert detect(cue.format(date)) == [("DATE_OF_BIRTH", date)]
    assert detect(f"Due {date}") == []


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("My name is Ana", ["Ana"]),
        ("my name is Ana de Vries", ["Ana"]),  # a limit: lower-case words end the name
        ("Full name: Ana Vries", ["Ana Vries"]),
        ('{"name": "Ana Vries"}', ["Ana Vries"]),
        ("I'm Ana Vries, hello", ["Ana Vries"]),
        ("Dear Mrs. Vries-Oak, welcome", ["Vries-Oak"]),
        ("This is Ana Vries speaking", ["Ana Vries"]),
        ("Please call Ana Vries", []),  # no cue
    ],
)
def test_finds_names_after_a_cue(text: str, names: list[str]) -> None:
    assert detect(text) == [("PERSON", name) for name in names]


def test_finds_known_names_anywhere() -> None:
    detector = RegexDetector(known_names=("Jane Doe", "C. Vries"))
    text = "ask JANE  DOE or c. vries, not Jane Doerr"
    assert detect(text, detector) == [("PERSON", "JANE  DOE"), ("PERSON", "c. vries")]
    assert detect("any, thing", RegexDetector(known_names=("",))) == []


def test_finds_a_social_security_number_without_dashes_only_after_a_cue() -> None:
    assert detect("My SSN is 900123456.") == [("US_SSN", "900123456")]
    assert detect("Social security number: 900123456") == [("US_SSN", "900123456")]
    assert detect("Case 900123456") == []


def test_finds_a_number_next_to_other_numbers() -> None:
    assert detect("order 12 4242 4242 4242 4242 99") == [("CREDIT_CARD", "4242 4242 4242 4242")]
    two = "4242424242424242 5555555555554444"
    assert [value for _, value in detect(two)] == two.split()
    assert detect("to DE75512108001245126199 please pay") == [("IBAN", "DE75512108001245126199")]


def test_invisible_characters_are_ignored_and_covered() -> None:
    value = "ana​.vries@exam­ple.com"
    assert detect(f"﻿to {value}!") == [("EMAIL", value)]


def test_positions_are_right_after_emoji() -> None:
    assert detect("\U0001f600\U0001f468‍\U0001f469 a@example.com") == [("EMAIL", "a@example.com")]


@pytest.mark.parametrize(
    "piece",
    [
        "a",
        "1",
        "1 ",
        "4242 ",
        "a.",
        "a@",
        "a@a.",
        "1.",
        ":",
        "a:",
        "+1",
        "(",
        "GB82",
        "gb82 ",
        "I'm A ",
    ]
    + ["my name is A", "born ", "ssn ", "born 1 of ", "-", "​", "4111111111111111 "],
)
def test_long_text_stays_fast(piece: str) -> None:
    text = (piece * 100_000)[:100_000]
    started = time.perf_counter()
    detect(text)
    assert time.perf_counter() - started < 5  # generous; quadratic time would take minutes


# --- Combining detectors ---


def test_overlapping_spans_become_one() -> None:
    spans = [
        Span(start=10, end=14, label="PERSON", score=0.9),
        Span(start=0, end=6, label="EMAIL", score=0.5),
        Span(start=4, end=8, label="PERSON", score=1.0),
    ]
    merged = merge(spans)
    assert [(s.start, s.end, s.label) for s in merged] == [(0, 8, "EMAIL"), (10, 14, "PERSON")]


def test_a_span_inside_a_longer_one_does_not_shorten_it() -> None:
    spans = [
        Span(start=0, end=20, label="ADDRESS"),
        Span(start=2, end=5, label="PERSON"),
        Span(start=15, end=25, label="PHONE"),
    ]
    assert [(s.start, s.end, s.label) for s in merge(spans)] == [(0, 25, "ADDRESS")]


def test_the_longest_span_may_start_later() -> None:
    spans = [Span(start=0, end=4, label="PERSON"), Span(start=2, end=12, label="EMAIL")]
    assert [(s.start, s.end, s.label) for s in merge(spans)] == [(0, 12, "EMAIL")]


def test_the_higher_score_wins_when_spans_are_equally_long() -> None:
    spans = [
        Span(start=0, end=4, label="PHONE", score=0.4),
        Span(start=0, end=4, label="US_SSN", score=0.8),
    ]
    for order in (spans, spans[::-1]):
        assert [s.label for s in merge(order)] == ["US_SSN"]


def test_touching_spans_stay_apart() -> None:
    spans = [Span(start=0, end=4, label="PERSON"), Span(start=4, end=8, label="PERSON")]
    assert merge(spans) == spans


def test_several_detectors_are_combined() -> None:
    text = "EMP-123456 is a@example.com"
    spans = asyncio.run(find(text, [Selected(RegexDetector()), Selected(EmployeeIdDetector())]))
    assert [s.label for s in spans] == ["EMPLOYEE_ID", "EMAIL"]


def test_min_score_is_applied_per_detector() -> None:
    low = Fixed(Span(start=0, end=1, label="PERSON", score=0.3))
    also_low = Fixed(Span(start=2, end=3, label="EMAIL", score=0.3))
    spans = asyncio.run(find("abc", [Selected(low, 0.5), Selected(also_low, 0.3)]))
    assert [s.label for s in spans] == ["EMAIL"]


def test_one_failing_detector_fails_the_whole_search() -> None:
    with pytest.raises(RuntimeError):
        asyncio.run(find("a@example.com", [Selected(RegexDetector()), Selected(Broken())]))


def test_positions_outside_the_text_are_errors() -> None:
    with pytest.raises(ValueError, match="outside the text"):
        asyncio.run(find("ab", [Selected(Fixed(Span(start=0, end=3, label="EMAIL")))]))


def test_text_over_the_limit_is_refused_without_repeating_it() -> None:
    with pytest.raises(TextTooLong) as error:
        asyncio.run(find("secret" * 2, [Selected(RegexDetector())], max_chars=11))
    assert "secret" not in str(error.value)
    assert asyncio.run(find("x" * 11, [Selected(RegexDetector())], max_chars=11)) == []


@pytest.mark.parametrize(
    "values",
    [
        {"start": 3, "end": 3, "label": "EMAIL"},
        {"start": -1, "end": 3, "label": "EMAIL"},
        {"start": 0, "end": 3, "label": "email"},
        {"start": 0, "end": 3, "label": "EMAIL>\n"},
        {"start": 0, "end": 3, "label": "EMAIL\n"},
        {"start": 0, "end": 3, "label": "EMAIL", "score": 1.1},
    ],
)
def test_impossible_spans_are_errors(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Span.model_validate(values)


# --- The custom detector example ---


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("EMP-123456", ["EMP-123456"]),
        ("Ask EMP-123456, then EMP-654321.", ["EMP-123456", "EMP-654321"]),
        ("TEMP-123456 EMP-12345 EMP-1234567", []),
        ("", []),
    ],
)
def test_custom_detector(text: str, found: list[str]) -> None:
    assert detect(text, EmployeeIdDetector()) == [("EMPLOYEE_ID", value) for value in found]
