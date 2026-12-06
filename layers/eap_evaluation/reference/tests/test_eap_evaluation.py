import asyncio

import pytest

# `import ...` sorts before `from ... import ...`, so this order is valid for any layer name.
import eap_contracts as contracts
from eap_evaluation import EvaluationLayer


def make_context() -> contracts.Context:
    return contracts.Context(
        request_id="req-test",
        tenant_id="test",
        messages=[contracts.Message(role="user", content="Hello")],
    )


def test_implements_the_layer_interface() -> None:
    layer = EvaluationLayer()
    assert isinstance(layer, contracts.Layer)
    assert layer.name == "evaluation"
    assert (layer.stage, layer.fail_mode) == ("finally", "open")
    assert layer.timeout_ms > 0


def test_stub_is_not_implemented_yet() -> None:
    # Replace this test once the layer is implemented.
    with pytest.raises(NotImplementedError):
        asyncio.run(EvaluationLayer().process(make_context()))
