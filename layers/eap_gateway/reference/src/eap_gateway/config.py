"""The gateway's configuration: targets, routes, and who may use them."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from eap_contracts import Context

Name = Annotated[str, StringConstraints(min_length=1)]
ANY_TENANT = "*"


class _Strict(BaseModel):
    # Unknown settings are errors, so a typo can't open a route.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Target(_Strict):
    """One provider with one model. The provider is registered in code by the same name."""

    zone: Name
    timeout_ms: int = Field(gt=0)
    """Time for the whole reply or, when streaming, until its first text."""


class Route(_Strict):
    """What applications ask for."""

    targets: tuple[Name, ...] = Field(min_length=1)
    zones: tuple[Name, ...] = Field(min_length=1)
    tenants: tuple[Name, ...] = Field(min_length=1)

    def allows(self, tenant_id: str) -> bool:
        return tenant_id in self.tenants or ANY_TENANT in self.tenants


class GatewayConfig(_Strict):
    default_route: Name
    requests_per_minute: int = Field(default=60, gt=0)
    """Per tenant and caller."""
    targets: dict[Name, Target]
    routes: dict[Name, Route]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.default_route not in self.routes:
            raise ValueError(f"unknown default route: {self.default_route}")
        for name, route in self.routes.items():
            if len(set(route.targets)) != len(route.targets):
                raise ValueError(f"route {name} lists a target twice")
            for target in route.targets:
                if target not in self.targets:
                    raise ValueError(f"route {name} has an unknown target: {target}")
                zone = self.targets[target].zone
                if zone not in route.zones:
                    raise ValueError(f"route {name} doesn't allow zone {zone} of target {target}")
        return self

    def route_for(self, context: Context) -> Route | None:
        """The route this request may use. None if it is unknown or not allowed: the caller
        can't tell which, so nobody can find out which routes exist."""
        settings = context.metadata.get("gateway", {})
        if not isinstance(settings, dict):
            return None
        name = settings.get("route", self.default_route)
        route = self.routes.get(name) if isinstance(name, str) else None
        return route if route is not None and route.allows(context.tenant_id) else None


class _File(_Strict):
    gateway: GatewayConfig


def load_config(path: str | Path) -> GatewayConfig:
    """Read a YAML file with one top-level `gateway:` key."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return _File.model_validate(data).gateway
