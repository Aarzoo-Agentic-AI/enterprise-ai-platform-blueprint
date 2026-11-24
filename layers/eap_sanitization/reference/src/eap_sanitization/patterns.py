"""The default detector: patterns and checksums. Local, fast, no account needed.

It misses most names and all addresses. See design.md for what to expect.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable, Iterator

from pydantic import BaseModel, ConfigDict

from eap_sanitization.spans import Span

# Characters that don't show on screen but break patterns.
INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))

# Repetition is limited in every pattern, so long or hostile text can't make them slow.
EMAIL = re.compile(r"(?<![\w.%+-])[\w.%+-]{1,64}@(?:[\w-]{1,63}\.){1,8}[^\W\d_]{2,24}")
PHONE = re.compile(
    r"(?<![\w+.-])(?:"
    r"\+[1-9][0-9]{0,2}(?:[ .()-]{0,2}[0-9]){6,13}"  # international
    r"|(?:1[ .-]?)?(?:\([2-9][0-9]{2}\) ?|[2-9][0-9]{2}[ .-]?)[2-9][0-9]{2}[ .-]?[0-9]{4}"
    r")(?![\w-]|\.[0-9])"
)
SSN = re.compile(r"(?<![\w-])(?!000|666)[0-9]{3}([ -])(?!00)[0-9]{2}\1(?!0000)[0-9]{4}(?![\w-])")
SSN_AFTER_CUE = re.compile(
    r"(?i:\bssn|\bsocial security(?: number)?)(?:\W{1,4}is)?\W{1,4}([0-9]{9})(?!\w)"
)
IPV4 = re.compile(r"(?<![\w.])[0-9]{1,3}(?:\.[0-9]{1,3}){3}(?!\w|\.[0-9])")
IPV6 = re.compile(r"(?<![\w:.])[0-9A-Fa-f]{0,4}:[0-9A-Fa-f:]{0,34}:[0-9A-Fa-f]{0,4}(?![\w:])")
DIGIT_GROUPS = re.compile(r"[0-9]+(?:[ .-][0-9]+)*")
IBAN_START = re.compile(r"(?<!\w)[A-Za-z]{2}[0-9]{2}(?=[0-9A-Za-z ])")
GROUP = re.compile(r"[^\W_]+")

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}\.?"
DATE = (
    r"[0-9]{4}[-/.][0-9]{1,2}[-/.][0-9]{1,2}"
    r"|[0-9]{1,2}[-/.][0-9]{1,2}[-/.][0-9]{2,4}"
    rf"|[0-9]{{1,2}}(?:st|nd|rd|th)? (?:of )?{MONTH},? [0-9]{{4}}"
    rf"|{MONTH} [0-9]{{1,2}}(?:st|nd|rd|th)?,? [0-9]{{4}}"
)
BIRTH_DATE = re.compile(
    r"(?i:\b(?:date of birth|birth ?date|birthday|dob|born)(?:\W{1,4}(?:is|on))?)"
    rf"\W{{1,5}}((?i:{DATE}))(?![0-9])"
)

WORD = r"[^\W\d_][\w'\u2019-]{0,40}"
NAME = rf"({WORD}(?: {WORD}){{0,2}})"
NAME_CUE = re.compile(
    r"(?i:\b(?:my|full|first|last|customer|patient|employee) name(?: is)?"
    r"|\"name\"|\b(?:mr|mrs|ms|dr)\.?)"
    rf"[ :\"]{{1,4}}{NAME}"
)
FULL_NAME_CUE = re.compile(rf"(?i:\bi am|\bi['\u2019]m|\bthis is) {NAME}")


class RegexDetector(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    known_names: tuple[str, ...] = ()
    """Names to always find. Regex can't find names by itself."""

    async def detect(self, text: str) -> list[Span]:
        # Match on the visible text, then translate positions back to the original.
        visible = text.translate(INVISIBLE)
        spans = list(self._detect(visible))
        if visible == text:
            return spans
        place = [i for i, char in enumerate(text) if ord(char) not in INVISIBLE]
        return [
            span.model_copy(update={"start": place[span.start], "end": place[span.end - 1] + 1})
            for span in spans
        ]

    def _detect(self, text: str) -> Iterator[Span]:
        for match in EMAIL.finditer(text):
            yield _span(match, "EMAIL")
        for match in PHONE.finditer(text):
            yield _span(match, "PHONE", 0.7)
        for match in SSN.finditer(text):
            yield _span(match, "US_SSN", 0.8)
        for match in SSN_AFTER_CUE.finditer(text):
            yield _span(match, "US_SSN", 0.9, group=1)
        for pattern in (IPV4, IPV6):
            for match in pattern.finditer(text):
                if _is_ip(match.group()):
                    yield _span(match, "IP_ADDRESS")
        for match in BIRTH_DATE.finditer(text):
            yield _span(match, "DATE_OF_BIRTH", 0.8, group=1)
        for run in DIGIT_GROUPS.finditer(text):
            yield from _checked(text, run.start(), run.end(), "CREDIT_CARD", is_card, 19)
        for match in IBAN_START.finditer(text):
            # Up to 34 characters, with room for the spaces between groups.
            stop = match.start() + 50
            yield from _checked(text, match.start(), stop, "IBAN", is_iban, 34, only_first=True)
        yield from self._names(text)

    def _names(self, text: str) -> Iterator[Span]:
        for name in self.known_names:
            words = r"\s{1,3}".join(re.escape(word) for word in name.split())
            if words:
                for match in re.finditer(rf"(?i)(?<!\w){words}(?!\w)", text):
                    yield _span(match, "PERSON")
        for pattern, at_least in ((NAME_CUE, 1), (FULL_NAME_CUE, 2)):
            for match in pattern.finditer(text):
                # A name is the capitalized words right after the cue.
                end, count = 0, 0
                for word in re.finditer(r"[^ ]+", match.group(1)):
                    if not word.group()[0].isupper():
                        break
                    end, count = match.start(1) + word.end(), count + 1
                if count >= at_least:
                    yield Span(start=match.start(1), end=end, label="PERSON", score=0.6)


def _span(match: re.Match[str], label: str, score: float = 1.0, group: int = 0) -> Span:
    return Span(start=match.start(group), end=match.end(group), label=label, score=score)


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _checked(
    text: str,
    start: int,
    stop: int,
    label: str,
    check: Callable[[str], bool],
    longest: int,
    only_first: bool = False,
) -> Iterator[Span]:
    """Find neighboring groups of characters that together pass a checksum.

    `12 4242 4242 4242 4242` holds a card number, although the first group isn't part of it.
    """
    groups = [(m.start(), m.end()) for m in GROUP.finditer(text, start, stop)]
    first = 0
    while first < len(groups):
        begin, best, value = groups[first][0], first, ""
        for last in range(first, len(groups)):
            if last > first and groups[last][0] - groups[last - 1][1] != 1:
                break  # more than one separator: not the same number
            value += text[slice(*groups[last])]
            if len(value) > longest:
                break
            if check(value) and not _inside_word(text, begin, groups[last][1]):
                best = last
                yield Span(start=begin, end=groups[last][1], label=label)
        if only_first:
            return
        first = best + 1


def _inside_word(text: str, start: int, end: int) -> bool:
    return (start > 0 and text[start - 1].isalnum()) or text[end : end + 1].isalnum()


def is_card(value: str) -> bool:
    """13 to 19 digits that start like a payment card and pass the Luhn check."""
    if not (value.isascii() and value.isdigit() and 13 <= len(value) <= 19):
        return False
    if value[0] not in "23456":
        return False
    digits = [int(d) * (2 if i % 2 else 1) for i, d in enumerate(reversed(value))]
    return sum(d - 9 if d > 9 else d for d in digits) % 10 == 0


def is_iban(value: str) -> bool:
    """15 to 34 characters that pass the IBAN check (mod 97)."""
    if not (value.isascii() and value.isalnum() and 15 <= len(value) <= 34):
        return False
    moved = value[4:] + value[:4]
    return int("".join(str(int(char, 36)) for char in moved)) % 97 == 1
