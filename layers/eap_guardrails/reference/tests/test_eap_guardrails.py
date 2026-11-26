import asyncio

import pytest

# `import ...` sorts before `from ... import ...`, so this order is valid for any layer name.
import eap_contracts as contracts
from eap_guardrails import GuardrailsLayer


def make_context() -> contracts.Context:
    return contracts.Context(
        request_id="req-test",
        tenant_id="test",
        messages=[contracts.Message(role="user", content="Hello")],
    )


def test_implements_the_layer_interface() -> None:
    layer = GuardrailsLayer()
    assert isinstance(layer, contracts.Layer)
    assert layer.name == "guardrails"
    assert layer.timeout_ms > 0


def test_stub_is_not_implemented_yet() -> None:
    # Replace this test once the layer is implemented.
    with pytest.raises(NotImplementedError):
        asyncio.run(GuardrailsLayer().process(make_context()))
