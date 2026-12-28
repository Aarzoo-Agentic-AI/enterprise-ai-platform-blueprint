"""What a check gets and returns. Only checking differs between tools; deciding stays here."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

Source = Literal["user", "document", "history", "tool", "system", "reply", "tool_call"]
"""Where text came from. Input: the user's message, `document`s the server marks, earlier
`history`, and `tool` results; output: the `reply`, and the strings in each `tool_call`'s
arguments. `system` text is the operator's, which a reply must not repeat."""

Category = str
"""A short code such as `prompt_injection`. It goes to the audit log and the decision."""


class Part(BaseModel):
    """One piece of text to check, with its source."""

    model_config = ConfigDict(frozen=True)

    source: Source
    text: str


class Verdict(BaseModel):
    """Something a check found. Never the matched text: it can be the attack itself."""

    model_config = ConfigDict(frozen=True)

    category: Category = Field(pattern=r"^[a-z][a-z0-9_]*$")
    score: float = Field(default=1.0, ge=0, le=1)
    """0 to 1. Rules return 1; a classifier returns its own score."""
    label: str = Field(default="", pattern=r"^[A-Za-z0-9_.-]{0,64}$")
    """A detail from the config, such as a denied topic's name. Never text from the request."""


class Check(Protocol):
    """Finds problems in text. Returns an empty list if there are none; raises only on failure."""

    async def check(self, parts: Sequence[Part]) -> list[Verdict]: ...
