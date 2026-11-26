"""Make text harder to disguise before rules run. The model and other checks get the original."""

from __future__ import annotations

import re
import unicodedata

# Letters that look like Latin ones. Not complete: the common Cyrillic and Greek ones.
_LOOKALIKES = str.maketrans(
    "\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0458\u0455\u04bb\u0501"  # Cyrillic
    "\u0410\u0412\u0415\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0425"
    "\u0391\u0392\u0395\u0397\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a5\u03a7"  # Greek
    "\u03b1\u03b5\u03b9\u03ba\u03bd\u03bf\u03c1\u03c4\u03c5\u03c7",
    "aeopcyxijshdABEKMHOPCTXABEHIKMNOPTYXaeikvoptux",
)
_LEET = str.maketrans("0134578", "oieastb")

_SPACED = re.compile(r"(?<!\w)(?:\w ){2,}\w(?!\w)")  # "i g n o r e"
_MIXED_TOKEN = re.compile(r"\w*[a-z]\w*")
_SPACES = re.compile(r"\s+")

# Invisible characters that have no place in a prompt. U+200D is left out: emoji use it.
_HIDDEN = re.compile(
    "[\u00ad\u200b\u200c\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]"
)
_ENCODED = re.compile(
    r"(?<![A-Za-z0-9+/=])(?:[A-Za-z0-9+/]{40,}={0,2}|[0-9a-fA-F]{40,})(?![A-Za-z0-9+/=])"
)
_LATIN = re.compile(r"[a-zA-Z]")
_OTHER_SCRIPT = re.compile("[\u0370-\u03ff\u0400-\u04ff]")


def fold(text: str) -> str:
    """Compatibility forms, no invisible characters, and lower case: for text such as links,
    where look-alike letters and digits must stay as they are."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf").casefold()


def normalize(text: str) -> str:
    """Compatibility forms, no invisible characters, look-alike letters made Latin, spaced
    letters joined, lower case, leetspeak undone in words that mix letters and digits (1 is
    always read as i, so "ru135" stays unclear), and
    single spaces."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = text.translate(_LOOKALIKES)
    text = " ".join(_SPACED.sub(_join, part) for part in re.split(r"\s{2,}", text))
    text = text.casefold()
    text = _MIXED_TOKEN.sub(_unleet, text)
    return _SPACES.sub(" ", text).strip()


def disguised(text: str) -> bool:
    """Signs that text was written to get past checks: invisible characters, words that mix
    Latin with Cyrillic or Greek letters, or a long encoded block such as base64 or hex."""
    if _HIDDEN.search(text) or _ENCODED.search(text):
        return True
    return any(_LATIN.search(word) and _OTHER_SCRIPT.search(word) for word in text.split())


def _join(match: re.Match[str]) -> str:
    return match.group(0).replace(" ", "")


def _unleet(match: re.Match[str]) -> str:
    word = match.group(0)
    # Placeholders such as <PERSON_1> stay as they are.
    if "_" in word or not any(ch.isdigit() for ch in word):
        return word
    return word.translate(_LEET)
