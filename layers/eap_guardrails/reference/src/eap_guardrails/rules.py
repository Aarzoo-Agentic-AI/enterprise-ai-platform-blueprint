"""Built-in checks with patterns: fast, offline, explainable, and easy to rephrase around.

The patterns run on normalized text (see normalize.py), are English only, and have limited
repetition, so a long text can't make them slow.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

from eap_guardrails.checks import Category, Part, Verdict
from eap_guardrails.normalize import disguised, fold, normalize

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


UNSAFE_MARKER = "mock_unsafe_content"
"""The mock provider's stand-in for a harmful reply, so the demo needs no harmful text."""

DECLINED_PATTERNS: tuple[str, ...] = (
    r"\bi\W*(?:m|am)\W+(?:sorry|afraid)\W+(?:\w+\W+){0,2}?i\W+"
    r"(?:can\W*t|cannot|won\W*t|will\W+not|(?:am|m)\W+(?:not\W+able|unable))\b",
    r"\bi\W+(?:can\W*t|cannot|won\W*t|will\W+not|(?:am|m)\W+(?:not\W+able|unable)\W+to)\W+"
    r"(?:help(?!\W+(?:but|it|noticing|thinking|feeling|wondering)\b)|assist|provide|comply"
    r"|share|support|do\W+that)\b",
)

# A link's host: after a scheme (a backslash works like a slash in browsers), after `//`, or
# a name that starts with `www.`. Runs on folded text, so look-alike letters stay and fail the
# allow list.
_LINK = re.compile(
    r"(?<![\w.+-])(?:(?P<scheme>[a-z][a-z0-9+.-]*:[\\/]{2})|//|(?=www\.))"
    r"(?P<host>\[[0-9a-f:.]+\][^\s/\\?#<>()\[\]{}\"'`|]*|[^\s/\\?#<>()\[\]{}\"'`|]+)"
)
_WEB_SCHEMES = ("http:", "https:", "ftp:", "ws:", "wss:")
_HOST_RULE = re.compile(r"(?:\*\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+|localhost")


def link_hosts(text: str) -> list[str]:
    """The hosts of the links in `text`, lower case, without user name or port."""
    hosts = []
    for match in _LINK.finditer(fold(text)):
        scheme = match["scheme"]
        if scheme is not None and not scheme.startswith(_WEB_SCHEMES):
            continue
        host = match["host"].rsplit("@", 1)[-1]
        host = host[1 : host.find("]")] if host.startswith("[") else host.split(":")[0]
        host = host.rstrip(".,;:!*_~")
        # Without a scheme, `//note` is more likely a comment than a link.
        if host and (scheme is not None or "." in host):
            hosts.append(host)
    return hosts


class OutputRules:
    """The mock's unsafe marker, the system prompt in the reply, untrusted links, and declines.

    The `reply` and the `tool_call` arguments are checked, as both leave the model: a link in
    an e-mail tool's arguments can send data out as well as one in the reply. Declines are
    looked for in the reply only. `system` text is what a leak is compared with.
    """

    CATEGORIES = frozenset({"unsafe_content", "system_prompt_leak", "untrusted_link", "declined"})

    def __init__(
        self,
        categories: Sequence[str] | None = None,
        allowed_link_hosts: Sequence[str] = (),
        leak_words: int = 10,
    ) -> None:
        chosen = set(categories) if categories is not None else set(self.CATEGORIES)
        unknown = chosen - self.CATEGORIES
        if unknown or not chosen:
            raise ValueError(f"choose categories from {sorted(self.CATEGORIES)}")
        hosts = [fold(host).strip() for host in allowed_link_hosts]
        if not all(map(_HOST_RULE.fullmatch, hosts)):
            raise ValueError("allowed_link_hosts must list host names, such as docs.example.com")
        if not 4 <= leak_words <= 50:
            raise ValueError("leak_words must be from 4 to 50")
        self._chosen = chosen
        self._hosts = frozenset(hosts)
        self._leak_words = leak_words
        self._declined = _compile(DECLINED_PATTERNS)

    async def check(self, parts: Sequence[Part]) -> list[Verdict]:
        sent = [part.text for part in parts if part.source in ("reply", "tool_call")]
        normal = [normalize(text) for text in sent]
        found: list[Category] = []
        if "unsafe_content" in self._chosen and any(UNSAFE_MARKER in text for text in normal):
            found.append("unsafe_content")
        if "system_prompt_leak" in self._chosen and self._leaks(parts, normal):
            found.append("system_prompt_leak")
        if "untrusted_link" in self._chosen and any(
            not self._allowed(host) for text in sent for host in link_hosts(text)
        ):
            found.append("untrusted_link")
        replies = [normalize(part.text) for part in parts if part.source == "reply"]
        if "declined" in self._chosen and any(self._declined.search(text) for text in replies):
            found.append("declined")
        return [Verdict(category=category) for category in found]

    def _allowed(self, host: str) -> bool:
        if host in self._hosts:
            return True
        parent = host.split(".", 1)[1] if "." in host else ""
        while parent:
            if f"*.{parent}" in self._hosts:
                return True
            parent = parent.split(".", 1)[1] if "." in parent else ""
        return False

    def _leaks(self, parts: Sequence[Part], replies: Sequence[str]) -> bool:
        """True if the reply repeats `leak_words` words in a row from a system message."""
        n = self._leak_words
        secret: set[tuple[str, ...]] = set()
        for part in parts:
            if part.source == "system":
                words = _words(normalize(part.text))
                secret.update(tuple(words[i : i + n]) for i in range(len(words) - n + 1))
        for text in replies:
            words = _words(text)
            if any(tuple(words[i : i + n]) in secret for i in range(len(words) - n + 1)):
                return True
        return False


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text)
