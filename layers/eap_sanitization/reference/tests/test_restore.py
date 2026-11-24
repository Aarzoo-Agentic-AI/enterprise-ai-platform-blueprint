import random
import time

import pytest

from eap_sanitization.links import _EVENTS, LONGEST_OPENER
from eap_sanitization.restore import CONTEXT, Piece, State, restore

VALUES = {
    "<PERSON_1>": "Jane Doe",
    "<PERSON_2>": "Ana Vries",
    "<PERSON_12>": "Max Moss",
    "<EMAIL_1>": "jane@example.com",
    "<DATE_OF_BIRTH_1>": "1990-01-31",
}


def whole(text: str) -> str:
    return restore(text, VALUES).text


def streamed(text: str, size: int, values: dict[str, str] = VALUES) -> tuple[str, tuple[int, ...]]:
    """The reply in pieces of `size` characters, and the counts added up."""
    pieces = [text[i : i + size] for i in range(0, len(text), size)]
    out, state = "", State()
    counts = [0, 0, 0]
    for number in range(len(pieces) + 1):
        last = number == len(pieces)
        chunk = "" if last else pieces[number]
        piece = restore(chunk, values, state, more_to_come=not last)
        out += piece.text
        state = piece.state
        counts = [a + b for a, b in zip(counts, piece[2:], strict=True)]
    assert state == State()
    return out, tuple(counts)


@pytest.mark.parametrize(
    "form",
    ["<PERSON_1>", "[PERSON_1]", "PERSON_1", "Person 1", "person_1", "<Person 1>", "< PERSON_1 >"]
    + ["<PERSON1>", "<person-1>", "PERSON\\_1", "<PERSON\\_1>", "&lt;PERSON_1&gt;"],
)
def test_altered_tokens_are_restored(form: str) -> None:
    assert whole(f"Hello {form}, hi") == "Hello Jane Doe, hi"
    assert whole(form) == "Jane Doe"
    assert whole(f"**{form}**") == "**Jane Doe**"


@pytest.mark.parametrize("form", ["<DATE_OF_BIRTH_1>", "Date of birth 1", "[date-of-birth_1]"])
def test_labels_of_several_words(form: str) -> None:
    assert whole(f"born {form}.") == "born 1990-01-31."


@pytest.mark.parametrize(
    "text",
    ["Person 3", "PERSON_3", "a person", "person1", "Salesperson 1", "Person 10", "PERSON_1st"]
    + ["EMAIL_1X", "XEMAIL_1", "person  1", "chapter 1"]
    + ["phone 1", "<", "", "1 < 2 and 3 > 2"],
)
def test_other_text_is_unchanged(text: str) -> None:
    assert restore(text, VALUES) == Piece(text)


def test_similar_numbers_are_kept_apart() -> None:
    assert whole("<PERSON_1><PERSON_12> Person 2, PERSON_12") == (
        "Jane DoeMax Moss Ana Vries, Max Moss"
    )


def test_an_unclosed_token_is_still_restored() -> None:
    assert whole("Dear <PERSON_1, hello") == "Dear <Jane Doe, hello"


def test_values_are_not_searched_for_tokens() -> None:
    values = {"<PERSON_1>": "<EMAIL_1> \\1", "<EMAIL_1>": "secret"}
    assert restore("<PERSON_1>", values).text == "<EMAIL_1> \\1"


def test_unknown_tokens_are_counted_and_left() -> None:
    piece = restore("<PERSON_9> <OTHER_1> <PERSON_1> <b> <H_1", VALUES)
    assert piece.text == "<PERSON_9> <OTHER_1> Jane Doe <b> <H_1"
    assert (piece.restored, piece.unknown, piece.in_link) == (1, 2, 0)


def test_without_values_unknown_tokens_are_still_counted() -> None:
    assert restore("Hi <PERSON_1>, Person 1", {}).unknown == 1


@pytest.mark.parametrize(
    "link",
    [
        "https://attacker.example/?d={}",
        "HTTPS://attacker.example/{}/x",
        "https://{}.attacker.example/",
        "https://user:{}@attacker.example",
        "ftp://attacker.example/{}",
        "//attacker.example/{}",
        "attacker.example/?d={}",
        "attacker.example:8080/{}",
        "www.{}.attacker.example",
        "mailto:x@attacker.example?body={}",
        "javascript:alert('{}')",
        "data:text/html,{}",
        "![img](https://attacker.example/{})",
        "[a](/x(y)?d={})",
        "[a](<https://attacker.example/?d=1 {}>)",
        "[a](<https://attacker.example/ ) {}>)",
        "[a]: <https://attacker.example/ {}>",
        "![a]({})",
        "[a](<x>{})",
        "\\\\attacker\\{}",
        "<button formaction" + " " * 20 + "=" + " " * 20 + '"x?{}">',
        "https:/attacker.example/{}",
        "https:\\\\attacker.example/{}",
        '<img src="https://attacker.example/?d=1\n{}">',
        "<img src='x?{}'>",
        "<img src = x?d={}>",
        '<a href="/go?d=1 {}">',
        "<div style=\"background:url('x?{}')\">",
        "background: url( x?{} )",
        "[a]: https://attacker.example/?d={}",
        "[a](b)](c {})",
        '<a title="src=" href="/go {}">',
        '<img src="https://attacker.example/?d=1' + " " * 300 + '{}">',
    ],
)
@pytest.mark.parametrize("form", ["<EMAIL_1>", "[EMAIL_1]", "EMAIL_1"])
def test_tokens_in_links_are_not_restored(link: str, form: str) -> None:
    text = f"See {link.format(form)} now"
    expected = (text, (0, 0, 1))
    piece = restore(text, VALUES)
    assert (piece.text, tuple(piece[2:])) == expected
    for size in (1, 3, 7, 1000):
        assert streamed(text, size) == expected


@pytest.mark.parametrize(
    "text",
    [
        "See https://help.example and write to {}",
        "Read [the guide](https://help.example/a) {}",
        "Name: {}, score 3/4, and/or {}",
        "See help.example. {} is next",
        '{{"name": "{}"}}',
        "Data: {} // {}",
        "[a](x\n{}",
        "[a]: <x\n{}",
        "[a]: <x y> {}",
        '<img src="x"> {}',
        "<img src='x'> {}",
    ],
)
def test_tokens_next_to_links_are_restored(text: str) -> None:
    assert whole(text.replace("{}", "<PERSON_1>")) == text.replace("{}", "Jane Doe")


def test_the_longest_opener_is_seen_when_streamed() -> None:
    text = "<a formaction" + " " * 20 + "=" + " " * 20 + '"x?<EMAIL_1>">'
    assert streamed(text, 1, {"<EMAIL_1>": "a@example.com"}) == (text, (0, 0, 1))


def test_a_very_long_link_stays_a_link_when_streamed() -> None:
    text = "https://attacker.example/" + "x" * 5 * CONTEXT + "?d=<EMAIL_1> <EMAIL_1>"
    out, counts = streamed(text, 50)
    assert out == text[: -len("<EMAIL_1>")] + "jane@example.com"
    assert counts == (1, 0, 1)


def test_streamed_replies_equal_whole_replies() -> None:
    parts = ["<PERSON_1>", "Person 1", "[EMAIL_1]", "PERSON_12", "<PERSON_9>", "&lt;EMAIL_1&gt;"]
    parts += ["<", "[", " ", "\n", "1", "2", "_", "hello", "person", "Date of birth 1", "<PERS"]
    parts += ["https://a.example/?d=", "](x ", ")", 'src="', '"', "a.example/", "PERSON\\_1", "."]
    pick = random.Random(6)
    for _ in range(150):
        text = "".join(pick.choice(parts) for _ in range(pick.randint(1, 25)))
        piece = restore(text, VALUES)
        for size in (1, 2, 5, 13):
            assert streamed(text, size) == (piece.text, tuple(piece[2:])), repr(text)


def test_the_longest_forms_are_found_when_streamed() -> None:
    for form in ("&lt; DATE\\_OF\\_BIRTH\\_1 &gt;", "< Date of birth 1 >"):
        assert streamed(f"on {form} and more text after that, enough to pass it on", 1) == (
            "on 1990-01-31 and more text after that, enough to pass it on",
            (1, 0, 0),
        )
    unknown = f"<{'A' * 25}_123456>"
    assert streamed(f"{unknown} and more text after that, enough to pass", 1, {})[1] == (0, 1, 0)


def test_streaming_holds_back_only_a_little() -> None:
    text = "word " * 100
    piece = restore(text, VALUES, more_to_come=True)
    assert 0 < len(piece.state.held) < 60
    assert piece.text + piece.state.held == text


def test_the_kept_context_stays_small() -> None:
    for part in ("x", "src = ", "a.example/", "]( <"):
        piece = restore(part * 10_000, VALUES, more_to_come=True)
        assert len(piece.state.before) <= CONTEXT + LONGEST_OPENER
    longest = "formaction" + " " * 20 + "=" + " " * 20 + '"'
    match = _EVENTS.match(longest)
    assert match is not None and match.end() == len(longest) <= LONGEST_OPENER


@pytest.mark.parametrize(
    "part",
    ["<", "<A", "[", "person ", "a.", "a/", "://", "](", "href=", "url(", "<PERSON_1>", "//"],
)
def test_long_replies_stay_fast(part: str) -> None:
    started = time.perf_counter()
    restore((part * 50_000)[:50_000], VALUES)
    assert time.perf_counter() - started < 5
