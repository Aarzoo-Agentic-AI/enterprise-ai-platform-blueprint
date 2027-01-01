"""The gateway's configuration: limits, risk classes, argument rules, MCP servers, allowlists.

The file is reviewed like code. It names tools; their code and schemas are registered in code
(see `Tool`), or come from an MCP server whose command and tool list it pins, so the file can't
make the gateway run anything that wasn't reviewed.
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


ServerName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
EnvName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Image = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._/:-]{0,254}@sha256:[0-9a-f]{64}$")
]
"""A container image pinned by its digest, as `name@sha256:<64 hex>`: a tag can be moved."""
Argument = Annotated[str, StringConstraints(min_length=1, max_length=4096, pattern=r"^[^\x00]*$")]


class ServerConfig(_Strict):
    """A local MCP server, started by the gateway and spoken to over its stdin and stdout.

    Remote servers over HTTP are designed, not built: `transport` takes only `stdio`.
    """

    transport: Literal["stdio"] = "stdio"
    runs_in: Literal["container", "process"] = "container"
    """`container` by default: no network, a read-only file system, and no privileges.
    `process` runs the command on the host, for servers you wrote and review like code."""
    command: tuple[Argument, ...] = ()
    """`process`: the program and its arguments, run as given, with no shell. `container`: the
    arguments after the image, if the image needs any."""
    image: Image | None = None
    """`container`: the image, by its digest."""
    env: tuple[EnvName, ...] = ()
    """The names of the variables the server gets from the gateway's environment, never the
    values, which stay out of this file."""
    tools_sha256: Digest
    """The SHA-256 of the server's tool list as it was reviewed; `python -m eap_tool_gateway pin`
    prints it. A list that hashes differently is refused with `server_changed`."""
    connect_timeout_s: float = Field(default=10, gt=0, le=300)
    memory_mb: int = Field(default=256, ge=16, le=65_536)
    """`container`: its memory limit."""
    pids: int = Field(default=64, ge=8, le=4096)
    """`container`: how many processes it may run."""

    @model_validator(mode="after")
    def _runs(self) -> ServerConfig:
        if self.runs_in == "process" and (not self.command or self.image is not None):
            raise ValueError("a server that runs in the process needs a command and no image")
        if self.runs_in == "container" and self.image is None:
            raise ValueError("a server that runs in a container needs an image, by its digest")
        return self


class ToolGatewayConfig(_Strict):
    limits: Limits = Field(default_factory=Limits)
    approval: Approval = Field(default_factory=Approval)
    servers: dict[ServerName, ServerConfig] = Field(default_factory=dict)
    """MCP servers, by name. A tool `name.tool` comes from the server `name` if it is listed
    here; a tool in the process can't take a listed server's name."""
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
