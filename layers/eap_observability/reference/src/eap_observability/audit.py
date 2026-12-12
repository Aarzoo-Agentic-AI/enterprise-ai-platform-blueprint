"""The two audit layers: the record in `finally`, and the gate in `pre`."""

from __future__ import annotations

from datetime import UTC, datetime

from eap_contracts import AUDIT_UNAVAILABLE, Context, Decision, FailMode, Stage
from eap_observability.chain import ChainWriter
from eap_observability.record import build_record

AUDIT = "observability.audit"
AUDIT_GATE = "observability.audit_gate"


class AuditLayer:
    """Put it last in `finally`: it records the layers that ran before it.

    It can't block (the reply is fixed before `finally`). A failed write raises, so the
    pipeline flags it, and marks the log unhealthy for the gate.
    """

    name: str = AUDIT
    stage: Stage = "finally"
    fail_mode: FailMode = "open"
    timeout_ms: int = 1000

    def __init__(self, writer: ChainWriter) -> None:
        self._writer = writer

    def process(self, context: Context) -> tuple[Context, Decision]:
        self._writer.append(build_record(context, datetime.now(UTC)))
        return context, Decision.allow()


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
