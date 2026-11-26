"""Prices, the cost of one request, and the spend per tenant and month."""

from __future__ import annotations

import threading
from collections.abc import Mapping
from decimal import Decimal
from typing import Protocol

from eap_finops.config import Price

MILLION = Decimal(1_000_000)


class PriceCatalog(Protocol):
    def price(self, model: str) -> Price | None:
        """Per million input and output tokens, or None if the model has no price."""
        ...


class ConfigCatalog:
    """The prices from `finops.yaml`."""

    def __init__(self, prices: Mapping[str, Price]) -> None:
        self._prices = dict(prices)

    def price(self, model: str) -> Price | None:
        return self._prices.get(model)


def cost(price: Price, input_tokens: int, output_tokens: int) -> Decimal:
    """Exact: decimals, no rounding."""
    return (input_tokens * price.input + output_tokens * price.output) / MILLION


def amount_text(value: Decimal) -> str:
    """A decimal as plain digits, never in exponent form: "0.0000001", not "1E-7"."""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


class SpendStore(Protocol):
    async def spent(self, tenant: str, month: str) -> Decimal:
        """What the tenant has spent in the month ("2026-11"); 0 if nothing yet."""
        ...

    async def add(self, tenant: str, month: str, amount: Decimal) -> None:
        """Add one request's cost. Must be safe for requests at the same time."""
        ...


class InMemorySpend:
    """Spend in this process only: each copy of the service counts on its own, and a
    restart forgets it. Use a shared store beyond one process (see extension-points.md)."""

    def __init__(self) -> None:
        self._totals: dict[tuple[str, str], Decimal] = {}
        self._lock = threading.Lock()  # layers may also run in worker threads

    async def spent(self, tenant: str, month: str) -> Decimal:
        with self._lock:
            return self._totals.get((tenant, month), Decimal(0))

    async def add(self, tenant: str, month: str, amount: Decimal) -> None:
        if amount < 0:
            raise ValueError("amounts are never negative")
        with self._lock:
            key = (tenant, month)
            self._totals[key] = self._totals.get(key, Decimal(0)) + amount
