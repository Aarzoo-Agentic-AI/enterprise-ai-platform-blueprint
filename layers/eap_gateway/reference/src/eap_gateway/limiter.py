"""Limits how many requests one caller may send."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from typing import NamedTuple, Protocol


class Limiter(Protocol):
    async def allow(self, key: tuple[str, str]) -> bool:
        """Count one request of this tenant and caller. False if it is over the limit."""
        ...


class _Bucket(NamedTuple):
    tokens: float
    updated: float


class InMemoryLimiter:
    """A token bucket per caller: short bursts are fine, the average is limited.

    For one process: every instance counts on its own.
    """

    def __init__(
        self, requests_per_minute: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limit = requests_per_minute
        self._clock = clock
        self._buckets: OrderedDict[tuple[str, str], _Bucket] = OrderedDict()  # oldest first

    async def allow(self, key: tuple[str, str]) -> bool:
        now = self._clock()
        self._drop_full(now)
        tokens, updated = self._buckets.get(key, _Bucket(self._limit, now))
        tokens = min(self._limit, tokens + (now - updated) * self._limit / 60)
        allowed = tokens >= 1
        self._buckets[key] = _Bucket(tokens - 1 if allowed else tokens, now)
        self._buckets.move_to_end(key)
        return allowed

    def _drop_full(self, now: float) -> None:
        # After a minute without requests a bucket is full again, the same as a new one.
        while self._buckets and now - next(iter(self._buckets.values())).updated >= 60:
            self._buckets.popitem(last=False)
