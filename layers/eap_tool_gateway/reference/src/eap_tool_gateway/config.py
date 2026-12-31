"""The gateway's configuration: limits, risk classes, argument rules, and allowlists.

The file is reviewed like code. It names tools; their code and schemas are registered in code
(see `Tool`), so the file can't make the gateway run anything it wasn't given.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

RiskClass = Literal["read", "write", "send", "spend", "irreversible"]
"""Set by the operator for each tool, never taken from a tool's own hints."""

PersonalData = Literal["value", "text"]
"""How an argument may receive personal data: `value`, an argument that is exactly one
placeholder; `text`, placeholders inside a text, never inside a link."""

ToolName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}\.[A-Za-z0-9_-]{1,64}$")]
"""`server.tool`, so no server can offer, or shadow, another server's tool."""

Name = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}$")]
Host = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]([a-z0-9-]{0,62}\.)*[a-z0-9-]{1,63}$")]
Prefix = Annotated[str, StringConstraints(pattern=r"^/[^\\\x00]*$")]


class _Strict(BaseModel):
    # Unknown settings are errors, so a typo can't turn a check off.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Limits(_Strict):
    calls_per_request: int = Field(default=10, ge=1)
    """Calls with the same request ID: the tool calls of one model reply."""
    calls_per_run: int = Field(default=50, ge=1)
    """Calls with the same run ID: everything one agent run asks for."""
    repeats: int = Field(default=3, ge=2)
    """The same call, with the same arguments, this many times in a row stops the run."""
    result_max_chars: int = Field(default=20_000, ge=1)
    runs_tracked: int = Field(default=10_000, ge=1)
    """Runs and requests whose counts are kept in memory; the oldest are forgotten first."""


class Approval(_Strict):
    required_for: tuple[RiskClass, ...] = ("send", "irreversible")
    """Calls of tools in these classes wait for a person."""
    second_person_for: tuple[RiskClass, ...] = ()
    """For these, the user can't approve their own call: someone else must."""
    timeout_s: float = Field(default=300, gt=0)
    """No answer in this time is no."""

    @model_validator(mode="after")
    def _second(self) -> Approval:
        if not set(self.second_person_for) <= set(self.required_for):
            raise ValueError("second_person_for names a class that doesn't need approval")
        return self


class ArgumentRule(_Strict):
    """Checks for one argument, after the schema. Every rule set must pass."""

    hosts: tuple[Host, ...] | None = None
    """A URL's host, or an email address's domain, must be one of these, exactly."""
    paths: tuple[Prefix, ...] | None = None
    """A path must stay under one of these prefixes, after resolving `..`."""
    min: float | None = None
    max: float | None = None
    pattern: str | None = None
    """The whole string must match this regular expression."""

    @model_validator(mode="after")
    def _usable(self) -> ArgumentRule:
        if all(
            value is None for value in (self.hosts, self.paths, self.min, self.max, self.pattern)
        ):
            raise ValueError("a rule must set at least one check")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("min is above max")
        if self.pattern is not None:
            try:
                re.compile(self.pattern)
            except re.error:
                raise ValueError("pattern is not a valid regular expression") from None
        return self


class ToolConfig(_Strict):
    risk: RiskClass
    timeout_ms: int = Field(default=5_000, ge=1, le=600_000)
    rules: dict[
        Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")], ArgumentRule
    ] = Field(default_factory=dict)
    """Per top-level argument, by name."""
    personal_data: dict[
        Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")], PersonalData
    ] = Field(default_factory=dict)
    """The top-level arguments that may receive real values instead of placeholders. None by
    default: a tool gets placeholders."""


class ToolGatewayConfig(_Strict):
    limits: Limits = Field(default_factory=Limits)
    approval: Approval = Field(default_factory=Approval)
    tools: dict[ToolName, ToolConfig] = Field(default_factory=dict)
    allow: dict[Name, dict[Name, tuple[ToolName, ...]]] = Field(default_factory=dict)
    """Tenant -> role -> tools. Empty by default: a tenant or role not listed can call nothing."""

    @model_validator(mode="after")
    def _known(self) -> ToolGatewayConfig:
        for name, settings in self.tools.items():
            waits = settings.risk in self.approval.required_for
            if "text" in settings.personal_data.values() and not waits:
                # Values inside a text go wherever the text goes, so a person checks it first.
                raise ValueError(f"text restoring needs a class that waits for a person: {name}")
        for roles in self.allow.values():
            for tools in roles.values():
                for tool in tools:
                    if tool not in self.tools:
                        raise ValueError(f"allow lists a tool with no config: {tool}")
        return self


class _File(_Strict):
    tool_gateway: ToolGatewayConfig


def load_config(path: str | Path) -> ToolGatewayConfig:
    """Read a YAML file with one top-level `tool_gateway:` key."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return _File.model_validate(data).tool_gateway
