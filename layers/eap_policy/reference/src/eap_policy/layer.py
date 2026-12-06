"""Policy Engine layer.

Implements the shared `Layer` interface from `eap_contracts` (see adr/0002).
"""

from __future__ import annotations

from eap_contracts import Context, Decision, FailMode, Stage


class PolicyLayer:
    """Decides from rules outside the code what this tenant and role may do."""

    name: str = "policy"
    stage: Stage = "pre"
    # Closed: without a decision, the request isn't known to be allowed.
    fail_mode: FailMode = "closed"
    timeout_ms: int = 50

    async def process(self, context: Context) -> tuple[Context, Decision]:
        """Inspect or change the context and return it with a decision."""
        raise NotImplementedError("TODO(extension): implement Policy Engine")
