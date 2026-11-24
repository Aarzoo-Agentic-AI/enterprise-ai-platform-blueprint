"""Keeps the token-to-value pairs, separately for each scope."""

from __future__ import annotations

import time
from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal, NamedTuple, Protocol


class Scope(NamedTuple):
    """Who may see the values. Two scopes never share anything."""

    tenant_id: str
    kind: Literal["request", "session"]
    owner: str  # the principal, for a session
    id: str  # a random ID for a request, the session ID for a session


class Vault(Protocol):
    async def put(self, scope: Scope, label: str, value: str) -> str:
        """Store a value and return its token. The same value gets the same token."""
        ...

    async def load(self, scope: Scope) -> Mapping[str, str]:
        """All tokens of a scope with their values, in one call."""
        ...

    async def delete(self, scope: Scope) -> None: ...


@dataclass
class _Entries:
    expires: float = 0.0
    values: dict[str, str] = field(default_factory=dict)  # by token
    tokens: dict[tuple[str, str], str] = field(default_factory=dict)  # by label and value
    counts: Counter[str] = field(default_factory=Counter)


class InMemoryVault:
    """For one process and for demos: not encrypted, lost on restart.

    A scope expires `ttl_seconds` after its last new or repeated value.
    """

    def __init__(self, ttl_seconds: float = 1800, clock: Callable[[], float] = time.monotonic):
        self._ttl = ttl_seconds
        self._clock = clock
        self._scopes: OrderedDict[Scope, _Entries] = OrderedDict()  # the next to expire first

    async def put(self, scope: Scope, label: str, value: str) -> str:
        self._drop_expired()
        entries = self._scopes.setdefault(scope, _Entries())
        entries.expires = self._clock() + self._ttl
        self._scopes.move_to_end(scope)
        token = entries.tokens.get((label, value))
        if token is None:
            entries.counts[label] += 1
            token = f"<{label}_{entries.counts[label]}>"
            entries.tokens[label, value] = token
            entries.values[token] = value
        return token

    async def load(self, scope: Scope) -> Mapping[str, str]:
        self._drop_expired()
        entries = self._scopes.get(scope)
        return dict(entries.values) if entries else {}

    async def delete(self, scope: Scope) -> None:
        self._scopes.pop(scope, None)

    def _drop_expired(self) -> None:
        now = self._clock()
        while self._scopes and next(iter(self._scopes.values())).expires <= now:
            self._scopes.popitem(last=False)
