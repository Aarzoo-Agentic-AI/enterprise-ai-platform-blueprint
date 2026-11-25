"""The admission check: the first layer in `pre`, before anything that costs money."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from eap_contracts import Context, Decision, FailMode, Provider, Stage
from eap_gateway.config import GatewayConfig, load_config
from eap_gateway.gateway import Gateway, Router
from eap_gateway.limiter import InMemoryLimiter, Limiter

RATE_LIMITED = "rate_limited"
MODEL_NOT_ALLOWED = "model_not_allowed"


class AdmitLayer:
    """Checks the request limit, the route, and the tenant's access to it."""

    name: str = "gateway.admit"
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 50

    def __init__(self, config: GatewayConfig, limiter: Limiter) -> None:
        self._config = config
        self._limiter = limiter

    async def process(self, context: Context) -> tuple[Context, Decision]:
        # The limit comes first, so guessing route names is limited, too.
        caller = context.principal.id if context.principal else ""
        if not await self._limiter.allow((context.tenant_id, caller)):
            return context, Decision.block(RATE_LIMITED)
        if self._config.route_for(context) is None:
            return context, Decision.block(MODEL_NOT_ALLOWED)
        return context, Decision.allow()


def load_gateway(
    path: str | Path,
    providers: Mapping[str, Provider],
    router: Router | None = None,
    limiter: Limiter | None = None,
) -> tuple[AdmitLayer, Gateway]:
    """Both pipeline parts from one config file. `providers` has one entry per target."""
    config = load_config(path)
    limiter = limiter or InMemoryLimiter(config.requests_per_minute)
    return AdmitLayer(config, limiter), Gateway(config, providers, router)
