"""`finops.meter`: the cost of every request, in `finally`, on every path."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from eap_contracts import Context, Decision, FailMode, Stage
from eap_finops.config import FinopsConfig
from eap_finops.costs import (
    ConfigCatalog,
    InMemorySpend,
    PriceCatalog,
    SpendStore,
    amount_text,
    cost,
)

METER = "finops.meter"
UNPRICED = "unpriced_model"

Clock = Callable[[], datetime]
_ROUTE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")


def month_of(moment: datetime) -> str:
    """The budget period: the calendar month in UTC, such as "2026-11"."""
    return moment.astimezone(UTC).strftime("%Y-%m")


class MeterLayer:
    """Prices the tokens the gateway recorded and adds the cost to the tenant's month.

    Writes `metadata["finops.meter"]`: cost, currency, priced, model, route, and month. Numbers
    and names only, never text. A model without a price is flagged, never counted as free.
    """

    name: str = METER
    stage: Stage = "finally"
    fail_mode: FailMode = "open"

    def __init__(
        self,
        config: FinopsConfig,
        store: SpendStore | None = None,
        catalog: PriceCatalog | None = None,
        clock: Clock | None = None,
        timeout_ms: int = 100,
    ) -> None:
        self.timeout_ms = timeout_ms
        self.store: SpendStore = store if store is not None else InMemorySpend()
        self._catalog = catalog if catalog is not None else ConfigCatalog(config.prices)
        self._currency = config.currency
        self._clock: Clock = clock or (lambda: datetime.now(UTC))

    async def process(self, context: Context) -> tuple[Context, Decision]:
        usage = context.usage
        month = month_of(self._clock())
        record: dict[str, Any] = {
            "cost": "0",
            "currency": self._currency,
            "priced": True,
            "model": usage.model,
            # Only for a request the gateway called a model for: its route was admitted.
            "route": _route(context) if usage.attempts else None,
            "month": month,
        }
        context.metadata[self.name] = record
        tokens = usage.input_tokens + usage.output_tokens
        if tokens == 0:  # blocked before the model, or no model answered
            return context, Decision.allow()
        price = self._catalog.price(usage.model) if usage.model else None
        if price is None:
            record.update(cost=None, priced=False)
            context.add_finding(self.name, kind=UNPRICED)
            return context, Decision.flag(UNPRICED)
        amount = cost(price, usage.input_tokens, usage.output_tokens)
        record["cost"] = amount_text(amount)
        await self.store.add(context.tenant_id, month, amount)
        return context, Decision.allow()


def _route(context: Context) -> str | None:
    settings = context.metadata.get("gateway")
    route = settings.get("route") if isinstance(settings, dict) else None
    return route if isinstance(route, str) and _ROUTE.fullmatch(route) else None
