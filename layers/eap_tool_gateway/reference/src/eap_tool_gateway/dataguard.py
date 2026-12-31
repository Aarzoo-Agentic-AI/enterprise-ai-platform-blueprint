"""The data guard: real values in place of placeholders, only in the arguments a tool lists.

Values come from the session scope of this tenant, user, and session, which the agent's
runtime names, never the call. A placeholder that isn't in that scope stays as it is, and so
does one in an argument that isn't listed, or inside a link: values are never put into a URL,
where they would go to whoever runs it. Only counts leave this module.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from eap_contracts import PLACEHOLDER, ToolCall
from eap_tool_gateway.config import PersonalData

_PLACEHOLDER = re.compile(PLACEHOLDER)
# A placeholder inside one of these is in a link: `https://…<EMAIL_1>`, `[x](<EMAIL_1>)`.
_LINK = re.compile(r"(?i)[a-z][a-z0-9+.-]*:|www\.|\]\(")


@dataclass(frozen=True)
class Restored:
    arguments: dict[str, Any]
    restored: int
    """Placeholders replaced by their values."""
    kept: int
    """Placeholders left as they are: in arguments not listed, not in the scope, or in links.
    One in an argument that isn't listed shows the model passing data where it wasn't
    expected."""


def restore(
    call: ToolCall, listed: Mapping[str, PersonalData], values: Mapping[str, str]
) -> Restored:
    arguments = dict(call.arguments)
    restored = 0
    for name, mode in listed.items():
        value = arguments.get(name)
        if not isinstance(value, str):
            continue
        if mode == "value":
            if _PLACEHOLDER.fullmatch(value) and value in values:
                arguments[name], restored = values[value], restored + 1
        else:
            arguments[name], count = _in_text(value, values)
            restored += count
    return Restored(arguments, restored, placeholders_in(arguments))


def placeholders_in(value: Any) -> int:
    """How many placeholders are in the strings of a value, at any depth."""
    if isinstance(value, str):
        return len(_PLACEHOLDER.findall(value))
    if isinstance(value, dict):
        return sum(placeholders_in(item) for item in value.values())
    if isinstance(value, list):
        return sum(placeholders_in(item) for item in value)
    return 0


def _in_text(text: str, values: Mapping[str, str]) -> tuple[str, int]:
    parts: list[str] = []
    count, end = 0, 0
    for match in _PLACEHOLDER.finditer(text):
        token = match.group()
        word_start = max(text.rfind(c, 0, match.start()) for c in " \t\n\r") + 1
        if token in values and not _LINK.search(text, word_start, match.start()):
            parts.append(text[end : match.start()] + values[token])
            count += 1
        else:
            parts.append(text[end : match.end()])
        end = match.end()
    parts.append(text[end:])
    return "".join(parts), count
