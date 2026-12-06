"""Observability & Audit layer.

Implements the shared `Layer` interface from `eap_contracts` (see adr/0002).
"""

from __future__ import annotations

from eap_contracts import Context, Decision, FailMode, Stage


class ObservabilityLayer:
    """Records a trace and metrics for every request, without raw prompts.

    The pipeline's minimal `audit` step (eap_pipeline.audit) runs today; this layer will add
    tracing and a tamper-evident audit log.
    """

    name: str = "observability"
    stage: Stage = "finally"
    # Open: losing a trace must never cost a user their reply.
    fail_mode: FailMode = "open"
    timeout_ms: int = 100

    async def process(self, context: Context) -> tuple[Context, Decision]:
        """Inspect or change the context and return it with a decision."""
        raise NotImplementedError("TODO(extension): implement Observability & Audit")
