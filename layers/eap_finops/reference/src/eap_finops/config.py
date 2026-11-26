"""The layer's configuration: prices and budgets."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")]
Amount = Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=10)]


class _Strict(BaseModel):
    # Unknown settings are errors, so a typo can't turn a budget off.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Price(_Strict):
    """Per million tokens, in the catalog's currency."""

    input: Amount
    output: Amount


class Budget(_Strict):
    monthly: Amount
    warn_at: Decimal = Field(default=Decimal("0.8"), ge=0, le=1)
    """The share of the budget from which requests are flagged."""


class Budgets(_Strict):
    default: Budget | None = None
    """For tenants not listed. Without it, unlisted tenants have no budget."""
    tenants: dict[Name, Budget] = Field(default_factory=dict)

    def for_tenant(self, tenant: str) -> Budget | None:
        return self.tenants.get(tenant, self.default)


class FinopsConfig(_Strict):
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    prices_as_of: date
    """When the prices were copied from the vendor: a reminder to check them."""
    prices: dict[Name, Price] = Field(default_factory=dict)
    """Per model, as the provider reports it. A model not listed is flagged, never free."""
    budgets: Budgets = Field(default_factory=Budgets)


class _File(_Strict):
    finops: FinopsConfig


def load_config(path: str | Path) -> FinopsConfig:
    """Read a YAML file with one top-level `finops:` key."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return _File.model_validate(data).finops
