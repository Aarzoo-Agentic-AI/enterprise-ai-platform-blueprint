"""FinOps layer.

Implements the shared `Layer` interface from `eap_contracts` (see adr/0002).
"""

from __future__ import annotations

from eap_contracts import Context, Decision, FailMode, Stage


class FinopsLayer:
    """Meters tokens and cost per request, and stops tenants that are over budget."""

    name: str = "finops"
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        """Inspect or change the context and return it with a decision."""
        raise NotImplementedError("TODO(extension): implement FinOps")
