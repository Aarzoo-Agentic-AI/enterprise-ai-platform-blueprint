"""`finops.budget_check`: stops a tenant whose monthly budget is used up, before the model."""

from __future__ import annotations

from datetime import UTC, datetime

from eap_contracts import BUDGET_EXCEEDED, Context, Decision, FailMode, Stage
from eap_finops.config import FinopsConfig
from eap_finops.costs import InMemorySpend, SpendStore, amount_text
from eap_finops.meter import Clock, month_of

BUDGET_CHECK = "finops.budget_check"
BUDGET_WARNING = "budget_warning"


class BudgetCheckLayer:
    """Compares the tenant's spend this month with its budget.

    At the budget or over it: block (`budget_exceeded`), which the HTTP service answers with
    429 `insufficient_quota`. From `warn_at` of the budget: allow and flag (`budget_warning`).
    A tenant without a budget is allowed. Writes `metadata["finops.budget_check"]`: spent,
    budget, and month, as numbers only.

    Requests running at the same time all see the spend from before them, so together they
    can go a little over the budget. The meter counts all of them afterwards.
    """

    name: str = BUDGET_CHECK
    stage: Stage = "pre"

    def __init__(
        self,
        config: FinopsConfig,
        store: SpendStore | None = None,
        clock: Clock | None = None,
        timeout_ms: int = 100,
        fail_mode: FailMode = "closed",
    ) -> None:
        self.timeout_ms = timeout_ms
        # Closed: without the spend, the budget can't be enforced. Open lets traffic through
        # while the spend store is down, unchecked.
        self.fail_mode: FailMode = fail_mode
        self.store: SpendStore = store if store is not None else InMemorySpend()
        self._budgets = config.budgets
        self._clock: Clock = clock or (lambda: datetime.now(UTC))

    async def process(self, context: Context) -> tuple[Context, Decision]:
        budget = self._budgets.for_tenant(context.tenant_id)
        if budget is None:
            return context, Decision.allow()
        month = month_of(self._clock())
        spent = await self.store.spent(context.tenant_id, month)
        context.metadata[self.name] = {
            "spent": amount_text(spent),
            "budget": amount_text(budget.monthly),
            "month": month,
        }
        if spent >= budget.monthly:
            context.add_finding(self.name, kind=BUDGET_EXCEEDED)
            return context, Decision.block(BUDGET_EXCEEDED)
        if spent >= budget.monthly * budget.warn_at:
            context.add_finding(self.name, kind=BUDGET_WARNING)
            return context, Decision.flag(BUDGET_WARNING)
        return context, Decision.allow()
