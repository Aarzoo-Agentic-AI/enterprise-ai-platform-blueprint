"""Knows which parts of a reply are inside a link, so no value is restored there.

A restored value in a link, an image address, or a page element could be sent to someone else.
When in doubt, this says "inside a link": the user then sees a token instead of a value.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_ATTRIBUTE = (
    r"(?:href|src|srcset|action|formaction|data|poster|background|cite|ping|style)"
    r"\s{0,20}=\s{0,20}"
)
# Openers are short and need nothing before them, so a piece of text can be scanned on its own.
_EVENTS = re.compile(
    rf"""
    (?P<angle>  \][(:]\s{{0,20}}< )                           # Markdown: [a](<...
  | (?P<paren>  \]\( )                                        # Markdown: [a](...
  | (?P<double> (?:{_ATTRIBUTE}|url\(\s{{0,20}}) " )          # HTML or CSS
  | (?P<single> (?:{_ATTRIBUTE}|url\(\s{{0,20}}) ' )
  | (?P<css>    url\( )
  | (?P<word>   [/\\]{{2}}                                    # https://, //host
              | (?:https?|ftp|wss?|mailto|tel|sms|data|javascript):
              | www\.
              | [\w-]\.[a-z]{{2,24}}(?::[0-9]{{1,5}})?[/?\#\\]  # host/path, no scheme
              | {_ATTRIBUTE}(?=[^\s"']) )
  | (?P<end>    [\s"')>] )
    """,
    re.IGNORECASE | re.VERBOSE,
)
LONGEST_OPENER = 64


class LinkScanner:
    """Walks through a text once. `state` holds the kinds of link that are open."""

    def __init__(self, text: str, state: Iterable[str] = ()) -> None:
        self._events = list(_EVENTS.finditer(text))
        self._next = 0
        self.state = set(state)

    def move_to(self, position: int) -> set[str]:
        """What is open at this position. Positions must not go down."""
        while self._next < len(self._events) and self._events[self._next].start() < position:
            self._apply(self._events[self._next])
            self._next += 1
        return self.state

    def outside_event(self, position: int) -> int:
        """The same position, or the start of the opener it would cut in two."""
        return next(
            (e.start() for e in self._events if e.start() < position < e.end()),
            position,
        )

    def _apply(self, event: re.Match[str]) -> None:
        state = self.state
        match event.lastgroup:
            case "angle":
                state |= {"angle", "paren"} if "(" in event.group() else {"angle"}
            case "end":
                self._close(event.group())
            case str(kind):
                state.add("paren" if kind == "css" else kind)

    def _close(self, char: str) -> None:
        state = self.state
        if char.isspace():
            state.discard("word")
        if char == "\n":
            state -= {"paren", "angle"}
        elif char == '"':
            state.discard("double")
        elif char == "'":
            state.discard("single")
        elif char == ">":
            state.discard("angle")
        elif char == ")" and "paren" in state:
            # `[a](x(y)z`: the link may go on until the next space.
            state.remove("paren")
            state.add("word")
