import asyncio

import pytest

from eap_contracts import Principal, ToolCall
from eap_tool_gateway import AllowlistToolGateway, ToolGateway


def make() -> AllowlistToolGateway:
    return AllowlistToolGateway({"support": frozenset({"tickets.search"})})


def test_implements_the_tool_gateway_interface() -> None:
    assert isinstance(make(), ToolGateway)


def test_stub_is_not_implemented_yet() -> None:
    # Replace this test once the gateway is implemented.
    call = ToolCall(id="call-1", name="tickets.search", arguments={"ticket_id": "T-1"})
    principal = Principal(id="agent-1", roles=("support",))
    with pytest.raises(NotImplementedError):
        asyncio.run(make().call("tenant-a", principal, "req-1", call))
