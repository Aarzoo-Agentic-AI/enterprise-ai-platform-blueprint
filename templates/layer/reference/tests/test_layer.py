import asyncio

import pytest

from ${package} import ${class_name}Layer


def test_layer_metadata() -> None:
    layer = ${class_name}Layer()
    assert layer.name == "${name}"
    assert layer.stage in {"pre", "post", "both", "finally"}
    assert layer.fail_mode in {"open", "closed"}
    assert layer.timeout_ms > 0


def test_stub_is_not_implemented_yet() -> None:
    # Replace this test once the layer is implemented.
    with pytest.raises(NotImplementedError):
        asyncio.run(${class_name}Layer().process(context=None))
