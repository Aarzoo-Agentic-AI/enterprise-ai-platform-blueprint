"""The hash chain: each record carries the hash of the one before it."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Protocol, runtime_checkable

from eap_observability.checkpoints import Checkpoint, CheckpointStore, Signer, canonical

logger = logging.getLogger(__name__)

ZERO = "0" * 64
"""The `prev` of a chain's first record."""

FAILURES_BEFORE_UNHEALTHY = 3
"""Checkpoints that fail in a row before the log counts as unprotected."""


def record_hash(record: dict[str, Any]) -> str:
    """SHA-256 of the record without its `hash` field, in canonical form, as hex."""
    return hashlib.sha256(canonical({k: v for k, v in record.items() if k != "hash"})).hexdigest()


@runtime_checkable
class AuditSink(Protocol):
    def append(self, day: str, line: bytes) -> None:
        """Append one chained record to the day's file. Raise if it wasn't written."""

    def sync(self) -> None:
        """Make what was appended safe on disk (fsync). Called at each checkpoint."""

    def close(self) -> None: ...


class DailyFiles:
    """One folder per chain, one JSON-lines file per day (UTC): `<chain>/<day>.jsonl`."""

    def __init__(self, directory: str | Path, chain: str) -> None:
        self._folder = Path(directory) / chain
        # A chain is new by definition: never append to a folder that already exists.
        self._folder.mkdir(parents=True, exist_ok=False)
        self._file: IO[bytes] | None = None
        self._day: str | None = None

    def append(self, day: str, line: bytes) -> None:
        if day != self._day:
            self.close()
            self._file = (self._folder / f"{day}.jsonl").open("ab")
            self._day = day
        assert self._file is not None
        start = self._file.tell()
        try:
            self._file.write(line + b"\n")
            self._file.flush()
        except BaseException:
            # Don't leave half a line for the next record to follow.
            try:
                self._file.truncate(start)
            except OSError:
                pass
            raise

    def sync(self) -> None:
        if self._file is not None:
            self._file.flush()
            os.fsync(self._file.fileno())

    def close(self) -> None:
        if self._file is not None:
            self.sync()
            self._file.close()
            self._file = None


class ChainWriter:
    """Chains, writes, and checkpoints records. One per running copy of the service.

    Safe for requests at the same time: the pipeline runs a synchronous layer in a thread.
    """

    def __init__(
        self,
        sink: AuditSink,
        chain: str,
        signer: Signer,
        checkpoints: CheckpointStore,
        every_records: int = 1000,
        every_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.chain = chain
        self._sink, self._signer, self._store = sink, signer, checkpoints
        self._every_records, self._every_seconds, self._clock = every_records, every_seconds, clock
        self._lock = threading.Lock()
        self._seq, self._prev, self._day = 0, ZERO, ""
        self._anchored = 0  # the last sequence number with a stored checkpoint
        self._since, self._last_attempt = 0, clock()
        self._write_ok = True
        self._checkpoint_failures = 0
        self.failures = {"write": 0, "checkpoint": 0}
        """Counts for the metrics: failed writes and failed checkpoints."""

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        """Chain and write one record; return it with `chain`, `seq`, `prev`, and `hash`."""
        day = str(record["time"])[:10]
        with self._lock:
            if self._day and day != self._day:
                self._checkpoint()  # anchor the last record of the day before
            chained = {**record, "chain": self.chain, "seq": self._seq + 1, "prev": self._prev}
            chained["hash"] = record_hash(chained)
            try:
                self._sink.append(day, canonical(chained))
            except Exception:
                self._write_ok = False
                self.failures["write"] += 1
                raise
            self._write_ok = True
            self._seq, self._prev, self._day = chained["seq"], chained["hash"], day
            self._since += 1
            if (
                self._since >= self._every_records
                or self._clock() - self._last_attempt >= self._every_seconds
            ):
                self._checkpoint()
            return chained

    def healthy(self) -> bool:
        """False after a failed write until one succeeds, or after checkpoints keep failing."""
        return self._write_ok and self._checkpoint_failures < FAILURES_BEFORE_UNHEALTHY

    def close(self) -> None:
        """Checkpoint what is left and close the file. Call it when the service stops."""
        with self._lock:
            self._checkpoint()
            self._sink.close()

    def _checkpoint(self) -> None:
        # The next try waits for the next interval, so a store that is down isn't hammered.
        self._since, self._last_attempt = 0, self._clock()
        if self._seq == self._anchored:
            return
        try:
            self._sink.sync()
            now = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            self._store.put(Checkpoint.signed(self._signer, self.chain, self._seq, self._prev, now))
        except Exception as error:
            self._checkpoint_failures += 1
            self.failures["checkpoint"] += 1
            # The error text may name paths or keys, so only its type is logged.
            logger.warning("audit checkpoint failed (%s)", type(error).__name__)
            return
        self._checkpoint_failures = 0
        self._anchored = self._seq
