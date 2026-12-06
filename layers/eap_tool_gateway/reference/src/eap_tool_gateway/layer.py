"""Agent / Tool Gateway: an interface stub.

Not a pipeline layer. The pipeline checks text going to and from the model; tool calls happen
between an agent and its tools, so the gateway sits there, and every call goes through it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from eap_contracts import Principal


@dataclass(frozen=True)
class ToolCall:
    """What the model asked for. Its arguments are untrusted, like any model output."""

    tool: str
    arguments: Mapping[str, Any] = field(default_factory=dict)


class ToolDenied(Exception):
    """The call isn't allowed. Says why by code, such as `not_allowed`, never with arguments."""


@runtime_checkable
class ToolGateway(Protocol):
    async def call(self, principal: Principal, call: ToolCall) -> Mapping[str, Any]: ...


class AllowlistToolGateway:
    """Allows only listed tools per role, and checks the arguments before the tool runs."""

    def __init__(self, allowed: Mapping[str, frozenset[str]]) -> None:
        self.allowed = allowed  # role -> tool names

    async def call(self, principal: Principal, call: ToolCall) -> Mapping[str, Any]:
        raise NotImplementedError("TODO(extension): implement Agent / Tool Gateway")
