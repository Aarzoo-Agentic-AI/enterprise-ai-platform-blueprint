import asyncio

import pytest

from eap_contracts import Principal
from eap_tool_gateway import AllowlistToolGateway, ToolCall, ToolGateway


def make() -> AllowlistToolGateway:
    return AllowlistToolGateway({"support": frozenset({"search_orders"})})


def test_implements_the_tool_gateway_interface() -> None:
    assert isinstance(make(), ToolGateway)


def test_stub_is_not_implemented_yet() -> None:
    # Replace this test once the gateway is implemented.
    call = ToolCall("search_orders", {"order_id": "A-1"})
    with pytest.raises(NotImplementedError):
        asyncio.run(make().call(Principal(id="agent-1", roles=("support",)), call))
