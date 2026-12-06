import asyncio

import pytest

from eap_contracts import Context
from eap_redteam import AttackSuite, PromptInjectionSuite


async def target(context: Context) -> Context:
    return context


def test_implements_the_attack_suite_interface() -> None:
    assert isinstance(PromptInjectionSuite(), AttackSuite)


def test_stub_is_not_implemented_yet() -> None:
    # Replace this test once the suite is implemented.
    with pytest.raises(NotImplementedError):
        asyncio.run(PromptInjectionSuite().run(target))
