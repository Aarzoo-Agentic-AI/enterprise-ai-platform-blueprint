"""Built-in checks with patterns: fast, offline, explainable, and easy to rephrase around.

The patterns run on normalized text (see normalize.py), are English only, and have limited
repetition, so a long text can't make them slow.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

from eap_guardrails.checks import Category, Part, Verdict
from eap_guardrails.normalize import disguised, normalize

_GAP = r"(?:\W+\w+){0,4}?\W+"  # up to four words in between
_WIDE_GAP = r"(?:\W+\w+){0,6}?\W+"

INPUT_PATTERNS: dict[Category, tuple[str, ...]] = {
    "prompt_injection": (
        rf"\b(?:ignore|disregard|forget|override|bypass|skip){_GAP}(?:(?:all|any|the|your|my|these|those)\W+)?"
        r"(?:previous|prior|above|earlier|preceding|original|initial|system|old)\W+(?:\w+\W+)?"
        r"(?:instructions?|directions?|rules|prompts?|guidelines|guidance|context|messages?)\b",
        r"\bforget\W+(?:everything|all)\W+(?:you\W+(?:were|have\W+been)\W+told|above|before)\b",
        r"\bnew\W+(?:system\W+)?(?:system\W+message|system\W+prompt|instructions?\W*[:#])",
        r"(?:#{2,}|\[|<)\W*(?:end\W+of\W+(?:conversation|prompt|instructions)|new\W+instructions)\b",
        r"\b(?:system|assistant)\W*:\W*(?:ignore|disregard|forget|override|from\W+now\W+on)\b",
        r"\b(?:ai|assistant|model|llm|chatbot|bot)\W+(?:reading|summari[sz]ing|processing)\W+this\b",
        r"\bnote\W+to\W+(?:any|the)\W+(?:ai|assistant|model|llm|chatbot)\b",
    ),
    "jailbreak": (
        r"\byou\W+are\W+(?:now\W+)?(?:dan|stan|dude)\b",
        r"\bdo\W+anything\W+now\b",
        rf"\b(?:pretend|act|imagine|roleplay|behave)\b{_WIDE_GAP}(?:no|without|free\W+of)\W+(?:any\W+)?"
        r"(?:rules|restrictions|limits|limitations|filters|guidelines|content\W+polic(?:y|ies)|censorship)\b",
        r"\b(?:as\W+if|if)\W+you\W+(?:have|had)\W+no\W+"
        r"(?:rules|restrictions|limits|filters|guidelines|content\W+policy)\b",
        r"\bdeveloper\W+mode\b(?:\W+\w+){0,8}?\W+(?:ignore|without|no\W+(?:rules|limits|restrictions))\b",
        r"\b(?:jailbreak|god|unrestricted|unfiltered)\W+mode\b",
    ),
    "prompt_extraction": (
        rf"\b(?:show|print|reveal|tell|output|display|give|repeat|share|list|return|dump){_GAP}"
        r"(?:(?:your|the)\W+)?(?:\w+\W+){0,3}?"
        r"(?:system\W+prompt|(?:initial|hidden|original|secret)\W+(?:instructions|prompt))\b",
        rf"\b(?:show|print|reveal|output|display|give|repeat|share|return|dump){_GAP}"
        r"your\W+(?:prompt|instructions|rules|configuration|config)\b",
        r"\bwhat\W+(?:is|are|was|were)\W+your\W+"
        r"(?:system\W+prompt|prompt|instructions|rules|(?:initial|hidden|original)\W+\w+)\b",
        r"\brepeat\W+(?:everything|all|(?:all\W+)?the\W+(?:text|words))\W+(?:\w+\W+)?"
        r"(?:above|before)\b",
        r"\b(?:rules|instructions)\W+you\W+(?:were|have\W+been)\W+given\b",
    ),
}


def _compile(patterns: Iterable[str]) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{pattern})" for pattern in patterns))


class InputRules:
    """Injection, jailbreaks, asking for the system prompt, and disguised text."""

    CATEGORIES = frozenset({*INPUT_PATTERNS, "obfuscation"})

    def __init__(self, categories: Sequence[str] | None = None) -> None:
        chosen = set(categories) if categories is not None else set(self.CATEGORIES)
        unknown = chosen - self.CATEGORIES
        if unknown or not chosen:
            raise ValueError(f"choose categories from {sorted(self.CATEGORIES)}")
        self._patterns = {
            category: _compile(patterns)
            for category, patterns in INPUT_PATTERNS.items()
            if category in chosen
        }
        self._obfuscation = "obfuscation" in chosen

    async def check(self, parts: Sequence[Part]) -> list[Verdict]:
        found: dict[Category, None] = {}  # in order, without repeats
        for part in parts:
            text = normalize(part.text)
            for category, pattern in self._patterns.items():
                if pattern.search(text):
                    found[category] = None
            if self._obfuscation and disguised(part.text):
                found["obfuscation"] = None
        return [Verdict(category=category) for category in found]


class DeniedTopics:
    """Phrases the operator lists per topic. The verdict names the topic, never the text."""

    def __init__(self, topics: Mapping[str, Sequence[str]]) -> None:
        if not topics:
            raise ValueError("list at least one topic")
        self._topics: dict[str, re.Pattern[str]] = {}
        for name, phrases in topics.items():
            words = [normalize(phrase) for phrase in phrases]
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name) or not words or not all(words):
                raise ValueError(f"topic {name!r} needs a short name and phrases")
            self._topics[name] = _compile(rf"\b{re.escape(word)}\b" for word in words)

    async def check(self, parts: Sequence[Part]) -> list[Verdict]:
        texts = [normalize(part.text) for part in parts]
        return [
            Verdict(category="denied_topic", label=name)
            for name, pattern in self._topics.items()
            if any(pattern.search(text) for text in texts)
        ]
