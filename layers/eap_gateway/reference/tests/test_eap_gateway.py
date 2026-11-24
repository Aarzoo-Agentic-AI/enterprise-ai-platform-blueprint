import asyncio

import pytest

# `import ...` sorts before `from ... import ...`, so this order is valid for any layer name.
import eap_contracts as contracts
from eap_gateway import AdmitLayer, Gateway


def make_context() -> contracts.Context:
    return contracts.Context(
        request_id="req-test",
        tenant_id="test",
        messages=[contracts.Message(role="user", content="Hello")],
    )


def test_the_parts_implement_the_interfaces() -> None:
    layer = AdmitLayer()
    assert isinstance(layer, contracts.Layer)
    assert (layer.name, layer.stage, layer.fail_mode) == ("gateway.admit", "pre", "closed")
    gateway = Gateway()
    assert isinstance(gateway, contracts.ModelCall)
    assert gateway.name == "gateway"


def test_the_stubs_are_not_implemented_yet() -> None:
    # Replace this test once the layer is implemented.
    with pytest.raises(NotImplementedError):
        asyncio.run(AdmitLayer().process(make_context()))
    with pytest.raises(NotImplementedError):
        asyncio.run(Gateway().call(make_context()))
