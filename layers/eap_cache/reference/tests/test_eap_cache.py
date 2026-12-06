import asyncio

import pytest

import eap_contracts as contracts
from eap_cache import CacheCall


class Model:
    name = "model"

    async def call(self, context: contracts.Context) -> contracts.Completion:
        return contracts.Completion(text="Hi")


def make_context() -> contracts.Context:
    return contracts.Context(
        request_id="req-test",
        tenant_id="test",
        messages=[contracts.Message(role="user", content="Hello")],
    )


def test_it_takes_the_place_of_the_call_step() -> None:
    cache = CacheCall(Model())
    assert isinstance(cache, contracts.ModelCall)
    assert cache.name == "cache"


def test_stub_is_not_implemented_yet() -> None:
    # Replace this test once the cache is implemented.
    with pytest.raises(NotImplementedError):
        asyncio.run(CacheCall(Model()).call(make_context()))
