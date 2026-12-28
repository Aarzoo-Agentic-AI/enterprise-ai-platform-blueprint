"""Agent / Tool Gateway: an interface stub. The code comes on Days 24 and 25 of v0.3.

Not a pipeline layer. The pipeline checks text going to and from the model; tool calls happen
between an agent and its tools, so the gateway sits there, and every call goes through it.
`ToolCall` and `ToolResult` are shared types in `eap_contracts` (see adr/0005).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, runtime_checkable

from eap_contracts import Principal, ToolCall, ToolResult


class ToolDenied(Exception):
    """The call isn't allowed. Says why by a shared code, such as `tool_not_allowed`, never
    with the arguments."""


@runtime_checkable
class ToolGateway(Protocol):
    async def call(
        self, tenant_id: str, principal: Principal, request_id: str, call: ToolCall
    ) -> ToolResult: ...


class AllowlistToolGateway:
    """Allows only listed tools per role, and checks the arguments before the tool runs."""

    def __init__(self, allowed: Mapping[str, frozenset[str]]) -> None:
        self.allowed = allowed  # role -> tool names

    async def call(
        self, tenant_id: str, principal: Principal, request_id: str, call: ToolCall
    ) -> ToolResult:
        raise NotImplementedError("TODO(extension): implement Agent / Tool Gateway")
