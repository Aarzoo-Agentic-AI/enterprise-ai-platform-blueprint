"""A spend store in a SQLite file, shared by every copy of the service on one machine.

The worked example in ../../extension-points.md. The same shape works for PostgreSQL: one
row per tenant and month, updated in a transaction. Amounts are stored as text, so they
stay exact decimals.

    budget_check, meter = load_layers("finops.yaml", store=SqliteSpend("spend.db"))

The calls are quick local file operations, so they run on the event loop. A store on the
network should use an async driver instead.
"""

from __future__ import annotations

import sqlite3
import threading
from decimal import Decimal
from pathlib import Path


class SqliteSpend:
    def __init__(self, path: str | Path, wait_s: float = 5.0) -> None:
        # Autocommit mode: transactions are started and ended explicitly below.
        self._db = sqlite3.connect(
            path, isolation_level=None, check_same_thread=False, timeout=wait_s
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS spend ("
            " tenant TEXT NOT NULL, month TEXT NOT NULL, amount TEXT NOT NULL,"
            " PRIMARY KEY (tenant, month))"
        )
        self._lock = threading.Lock()  # one connection, used by one call at a time

    async def spent(self, tenant: str, month: str) -> Decimal:
        with self._lock:
            return self._read(tenant, month)

    async def add(self, tenant: str, month: str, amount: Decimal) -> None:
        if amount < 0:
            raise ValueError("amounts are never negative")
        with self._lock:
            # IMMEDIATE takes the write lock first, so another process can't add between
            # this read and this write; it waits up to `wait_s` instead.
            self._db.execute("BEGIN IMMEDIATE")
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

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _read(self, tenant: str, month: str) -> Decimal:
        row = self._db.execute(
            "SELECT amount FROM spend WHERE tenant = ? AND month = ?", (tenant, month)
        ).fetchone()
        return Decimal(row[0]) if row else Decimal(0)
