# FinOps: Extension Points

> Planned: the interfaces below are the design for the code on Day 11. Nothing here runs yet.

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Spend store** | `SpendStore`: `spent` and `add` per tenant and month | In memory | SQLite, PostgreSQL, Redis: anything shared by every copy of the service |
| **Price source** | `PriceCatalog`: the price of a model | `prices` in `finops.yaml` | Prices from your own price service or contract file |
| **Budgets** | `budgets` in `finops.yaml` | Per tenant, with a default | Budgets from your tenant database |
| **Actions per state** | Config: `unpriced` | `flag` | `block` once the catalog is complete |

```python
class SpendStore(Protocol):
    async def spent(self, tenant: str, month: str) -> Decimal:
        """What the tenant has spent in the month ("2026-11"); 0 if nothing yet."""

    async def add(self, tenant: str, month: str, amount: Decimal) -> None:
        """Add one request's cost. Must be safe for requests at the same time."""


class PriceCatalog(Protocol):
    def price(self, model: str) -> Price | None:
        """Per million input and output tokens, or None if the model has no price."""
```

## Worked example: spend shared by every copy of the service

With the in-memory store, each copy of the service counts on its own, so a tenant gets its budget once per copy. This store keeps the spend in a SQLite file that the copies on one machine share; the same shape works for PostgreSQL. The code will be in `reference/examples/`.

1. **Write the store**

   ```python
   class SqliteSpend:
       def __init__(self, path: str) -> None:
           self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
           self._db.execute(
               "CREATE TABLE IF NOT EXISTS spend (tenant TEXT, month TEXT, amount TEXT,"
               " PRIMARY KEY (tenant, month))"
           )
           self._lock = asyncio.Lock()

       async def spent(self, tenant: str, month: str) -> Decimal:
           row = self._db.execute(
               "SELECT amount FROM spend WHERE tenant = ? AND month = ?", (tenant, month)
           ).fetchone()
           return Decimal(row[0]) if row else Decimal(0)

       async def add(self, tenant: str, month: str, amount: Decimal) -> None:
           async with self._lock:  # one writer at a time in this process
               self._db.execute("BEGIN IMMEDIATE")  # and across processes
               total = await self.spent(tenant, month) + amount
               self._db.execute(
                   "INSERT INTO spend VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET amount = ?",
                   (tenant, month, str(total), str(total)),
               )
               self._db.execute("COMMIT")
   ```

   Amounts are stored as text, so they stay exact decimals.

2. **Pass it to the layers.** The store is code, not config, so a config file can't point the layer somewhere else.

   ```python
   budget_check, meter = load_layers("finops.yaml", store=SqliteSpend("spend.db"))
   ```

3. **Test it** with two stores on the same file: spend added by one is seen by the other, and many additions at the same time add up exactly.

## Adding a price source

1. Return `None` for a model you don't know. The meter records it as unpriced; never return a price of 0 for it.
2. Keep the date the prices are from, and show it, as `prices_as_of` does.
3. Load prices at startup or cache them. The meter runs on every request and has a short timeout.

## Rules for plug-ins

- Depend only on `eap_contracts` and this package, never on another layer's package.
- Use `Decimal` for money, never floats.
- Respect the timeout; the pipeline applies the fail mode when it runs out.
- Store numbers only: tenant, month, amounts. Never prompts or replies.
- Be safe for concurrent use: one store serves many requests.
