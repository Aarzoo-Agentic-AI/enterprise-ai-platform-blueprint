"""The two audit layers: the record in `finally`, and the gate in `pre`."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

from eap_contracts import AUDIT_UNAVAILABLE, Context, Decision, FailMode, Stage
from eap_observability.chain import ChainWriter
from eap_observability.record import build_record
from eap_observability.trace import Metrics

AUDIT = "observability.audit"
AUDIT_GATE = "observability.audit_gate"


class AuditLayer:
    """Put it last in `finally`: it records the layers that ran before it.

    It can't block (the reply is fixed before `finally`). A failed write raises, so the
    pipeline flags it, and marks the log unhealthy for the gate. With `metrics`, failed
    writes and checkpoints are counted as `eap.audit.failures`.
    """

    name: str = AUDIT
    stage: Stage = "finally"
    fail_mode: FailMode = "open"
    timeout_ms: int = 1000

    def __init__(self, writer: ChainWriter, metrics: Metrics | None = None) -> None:
        self._writer = writer
        self._metrics = metrics
        self._counted = dict(writer.failures)
        self._lock = threading.Lock()

    @property
    def writer(self) -> ChainWriter:
        """The chain writer: `close()` it when the service stops, for a last checkpoint."""
        return self._writer

    def process(self, context: Context) -> tuple[Context, Decision]:
        try:
            self._writer.append(build_record(context, datetime.now(UTC)))
        finally:
            self._count_failures()
        return context, Decision.allow()

    def _count_failures(self) -> None:
        if self._metrics is None:
            return
        with self._lock:
            for kind, total in self._writer.failures.items():
                if total > self._counted.get(kind, 0):
                    self._metrics.add(
                        "eap.audit.failures", total - self._counted.get(kind, 0), {"kind": kind}
                    )
                    self._counted[kind] = total


class AuditGateLayer:
    """Put it first in `pre`: it refuses new requests while the audit log can't be written.

    Blocked requests still reach the audit layer in `finally`, so the first write that
    succeeds lifts the block.
    """

    name: str = AUDIT_GATE
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 50

    def __init__(self, writer: ChainWriter) -> None:
        self._writer = writer

    async def process(self, context: Context) -> tuple[Context, Decision]:
        if self._writer.healthy():
            return context, Decision.allow()
        return context, Decision.block(AUDIT_UNAVAILABLE)
