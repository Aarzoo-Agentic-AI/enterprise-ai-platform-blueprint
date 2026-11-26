# FinOps: Extension Points

> The interfaces are built ([costs.py](reference/src/eap_finops/costs.py)), and so is the worked example below ([sqlite_spend.py](reference/examples/sqlite_spend.py)).

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Spend store** | `SpendStore`: `spent` and `add` per tenant and month | In memory | SQLite, PostgreSQL, Redis: anything shared by every copy of the service |
| **Price source** | `PriceCatalog`: the price of a model | `prices` in `finops.yaml` | Prices from your own price service or contract file |
| **Budgets** | `budgets` in `finops.yaml` | Per tenant, with a default | Budgets from your tenant database |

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

With the in-memory store, each copy of the service counts on its own, so a tenant gets its budget once per copy. This store keeps the spend in a SQLite file that the copies on one machine share; the same shape works for PostgreSQL. The full code, with tests, is in [reference/examples/sqlite_spend.py](reference/examples/sqlite_spend.py).

1. **Write the store**

   ```python
   class SqliteSpend:
       def __init__(self, path: str) -> None:
           self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
           self._db.execute(
               "CREATE TABLE IF NOT EXISTS spend (tenant TEXT NOT NULL, month TEXT NOT NULL,"
               " amount TEXT NOT NULL, PRIMARY KEY (tenant, month))"
           )
           self._lock = threading.Lock()  # one connection, used by one call at a time

       async def spent(self, tenant: str, month: str) -> Decimal:
           with self._lock:
               return self._read(tenant, month)

       async def add(self, tenant: str, month: str, amount: Decimal) -> None:
           with self._lock:
               self._db.execute("BEGIN IMMEDIATE")  # other processes wait between read and write
               try:
                   total = self._read(tenant, month) + amount
                   self._db.execute(
                       "INSERT INTO spend VALUES (?, ?, ?)"
                       " ON CONFLICT (tenant, month) DO UPDATE SET amount = excluded.amount",
                       (tenant, month, str(total)),
                   )
               except BaseException:
                   self._db.execute("ROLLBACK")
                   raise
               self._db.execute("COMMIT")

       def _read(self, tenant: str, month: str) -> Decimal:
           row = self._db.execute(
               "SELECT amount FROM spend WHERE tenant = ? AND month = ?", (tenant, month)
           ).fetchone()
           return Decimal(row[0]) if row else Decimal(0)
   ```

   Amounts are stored as text, so they stay exact decimals. The read happens inside the write transaction, so no other copy can add in between. The calls are quick local file operations, so they run on the event loop; a store on the network should use an async driver.

2. **Pass it to the layers.** The store is code, not config, so a config file can't point the layer somewhere else.

   ```python
   budget_check, meter = load_layers("finops.yaml", store=SqliteSpend("spend.db"))
   ```

3. **Test it** with two stores on the same file: spend added by one is seen by the other, and many additions at the same time add up exactly. [test_eap_finops_budget.py](reference/tests/test_eap_finops_budget.py) does both, with 400 additions from eight threads on four connections.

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
