"""AI Gateway: stubs for the two pipeline parts. Design only for now; see design.md."""

from __future__ import annotations

from eap_contracts import Completion, Context, Decision, FailMode, Stage


class AdmitLayer:
    """Checks the route, the tenant's access, and the request limit."""

    name: str = "gateway.admit"
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 50

    async def process(self, context: Context) -> tuple[Context, Decision]:
        raise NotImplementedError("TODO(extension): implement the admission check")


class Gateway:
    """The pipeline's `call` step: sends the request to a target of its route, with fallback."""

    name: str = "gateway"

    async def call(self, context: Context) -> Completion:
        raise NotImplementedError("TODO(extension): implement routing and fallback")
