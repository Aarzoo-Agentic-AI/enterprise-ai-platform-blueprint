"""Where placeholders' values are kept: the scope that owns them, and how to read them.

Sanitization writes values and gives placeholders; the Tool Gateway reads values back, only
into the arguments a tool lists. Both use these types, so neither imports the other (adr/0005).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, NamedTuple, Protocol

PLACEHOLDER = r"<[A-Z][A-Z0-9_]{0,24}_[0-9]{1,6}>"
"""A placeholder as Sanitization writes it, such as `<EMAIL_1>`. At most 34 characters."""


class Scope(NamedTuple):
    """Who may see the values. Two scopes never share anything."""

    tenant_id: str
    kind: Literal["request", "session"]
    owner: str  # the principal, for a session
    id: str  # a random ID for a request, the session ID for a session


class VaultReader(Protocol):
    async def load(self, scope: Scope) -> Mapping[str, str]:
        """All placeholders of a scope with their values, in one call."""
        ...
