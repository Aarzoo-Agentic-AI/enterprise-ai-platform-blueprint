"""Puts values back into a reply, whole or piece by piece. No I/O and no state of its own."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import NamedTuple

from eap_contracts import PLACEHOLDER
from eap_sanitization.links import LONGEST_OPENER, LinkScanner

# A correct token, known or not. At most 34 characters.
WELL_FORMED = PLACEHOLDER

CONTEXT = 2 * LONGEST_OPENER


class State(NamedTuple):
    """What to remember between two pieces of a streamed reply. Holds tokens, never values."""

    held: str = ""  # not decided yet
    before: str = ""  # the end of the text that is done
    links: tuple[str, ...] = ()  # the kinds of link open where `before` starts


START = State()


class Piece(NamedTuple):
    text: str
    state: State = START
    restored: int = 0
    unknown: int = 0
    in_link: int = 0


def restore(
    text: str, values: Mapping[str, str], state: State = START, *, more_to_come: bool = False
) -> Piece:
    """Replace tokens by their values, also tokens the model has rewritten a little.

    With `more_to_come`, the end of the text is held back, so a token cut in two is found.
    """
    start = len(state.before)
    full = state.before + state.held + text
    matches = list(_tokens(values).finditer(full, start))

    cut = len(full)
    if more_to_come:
        cut = max(start, cut - _longest(values))
        # A token that crosses the cut is complete, because it is shorter than what is held.
        cut = next((m.end() for m in matches if m.start() < cut < m.end()), cut)

    links = LinkScanner(full, state.links)
    done: list[str] = []
    position, restored, unknown, in_link = start, 0, 0, 0
    for match in matches:
        if match.start() >= cut:
            break
        value = values.get(_canonical(match))
        if value is None:
            unknown += match["strict"] is not None
        elif links.move_to(match.start()):
            in_link += 1
        else:
            restored += 1
            done += [full[position : match.start()], value]
            position = match.end()
    done.append(full[position:cut])

    after = _state(full, cut, state.links) if more_to_come else START
    return Piece("".join(done), after, restored, unknown, in_link)


def _state(full: str, cut: int, links: Iterable[str]) -> State:
    scanner = LinkScanner(full, links)
    start = scanner.outside_event(max(cut - CONTEXT, 0))
    return State(full[cut:], full[start:cut], tuple(sorted(scanner.move_to(start))))


def _longest(values: Mapping[str, str]) -> int:
    """Longer than any form of a token, with one more character to see where it ends."""
    return max([35, *(2 * len(token) + 13 for token in values)])


def _tokens(values: Mapping[str, str]) -> re.Pattern[str]:
    return _pattern(frozenset(token[1:-1].rpartition("_")[0] for token in values))


@lru_cache(maxsize=256)
def _pattern(labels: frozenset[str]) -> re.Pattern[str]:
    strict = f"(?P<strict>{WELL_FORMED})"
    if not labels:
        return re.compile(strict)
    # `<PERSON_1>` comes back as `[PERSON_1]`, `Person 1`, `PERSON\_1`, `&lt;PERSON_1&gt;`, ...
    gap = r"(?:\\?_|-| )"
    label = "|".join(gap.join(map(re.escape, label.split("_"))) for label in sorted(labels))
    number = "[0-9]{1,6}"
    bracketed = rf"(?:<|\[|&lt;) ?(?P<loose>{label}){gap}?(?P<loose_n>{number}) ?(?:>|\]|&gt;)"
    bare = rf"(?<!\w)(?P<bare>{label}){gap}(?P<bare_n>{number})(?!\w)"
    return re.compile(f"{strict}|(?i:{bracketed}|{bare})")


def _canonical(match: re.Match[str]) -> str:
    groups = match.groupdict()
    if groups["strict"] is not None:
        return str(groups["strict"])
    kind = "loose" if groups["loose"] is not None else "bare"
    label = re.sub(r"\\?_|-| ", "_", groups[kind]).upper()
    return f"<{label}_{groups[f'{kind}_n']}>"
