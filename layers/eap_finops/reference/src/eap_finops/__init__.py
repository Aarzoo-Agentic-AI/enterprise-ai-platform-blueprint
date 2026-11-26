"""FinOps: the cost of every request, and budgets per tenant."""

from __future__ import annotations

from pathlib import Path

from eap_finops.budget import BUDGET_CHECK, BUDGET_WARNING, BudgetCheckLayer
from eap_finops.config import Budget, Budgets, FinopsConfig, Price, load_config
from eap_finops.costs import (
    ConfigCatalog,
    InMemorySpend,
    PriceCatalog,
    SpendStore,
    amount_text,
    cost,
)
from eap_finops.meter import METER, UNPRICED, MeterLayer, month_of


def load_layers(
    path: str | Path,
    store: SpendStore | None = None,
    catalog: PriceCatalog | None = None,
) -> tuple[BudgetCheckLayer, MeterLayer]:
    """Both layers from one file, sharing one spend store: the meter adds, the check reads.

    The store is passed in code, never named in the file, so a config change can't send
    the spend somewhere else. Without one, spend is kept in memory in this process.
    """
    config = load_config(path)
    shared = store if store is not None else InMemorySpend()
    return BudgetCheckLayer(config, shared), MeterLayer(config, shared, catalog)


__all__ = [
    "BUDGET_CHECK",
    "BUDGET_WARNING",
    "METER",
    "UNPRICED",
    "Budget",
    "BudgetCheckLayer",
    "Budgets",
    "ConfigCatalog",
    "FinopsConfig",
    "InMemorySpend",
    "MeterLayer",
    "Price",
    "PriceCatalog",
    "SpendStore",
    "amount_text",
    "cost",
    "load_config",
    "load_layers",
    "month_of",
]
