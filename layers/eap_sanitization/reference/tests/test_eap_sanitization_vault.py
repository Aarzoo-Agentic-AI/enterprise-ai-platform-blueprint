import asyncio
import re
from collections.abc import Coroutine, Mapping
from typing import Any

import pytest

from eap_sanitization import InMemoryVault, Scope

SCOPE = Scope("acme", "session", "ana", "s1")


def run[T](work: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(work)


def load(vault: InMemoryVault, scope: Scope = SCOPE) -> Mapping[str, str]:
    return run(vault.load(scope))


def test_tokens_are_numbered_per_label() -> None:
    vault = InMemoryVault()
    pairs = [("EMAIL", "a"), ("EMAIL", "b"), ("PERSON", "a"), ("EMAIL", "a")]
    tokens = [run(vault.put(SCOPE, label, value)) for label, value in pairs]
    assert tokens == ["<EMAIL_1>", "<EMAIL_2>", "<PERSON_1>", "<EMAIL_1>"]
    assert load(vault) == {"<EMAIL_1>": "a", "<EMAIL_2>": "b", "<PERSON_1>": "a"}


@pytest.mark.parametrize(
    "other",
    [
        Scope("other", "session", "ana", "s1"),
        Scope("acme", "request", "ana", "s1"),
        Scope("acme", "session", "bob", "s1"),
        Scope("acme", "session", "ana", "s2"),
    ],
)
def test_scopes_share_nothing(other: Scope) -> None:
    vault = InMemoryVault()
    run(vault.put(SCOPE, "EMAIL", "a"))
    assert load(vault, other) == {}
    assert run(vault.put(other, "EMAIL", "b")) == "<EMAIL_1>"
    run(vault.delete(other))
    assert load(vault) == {"<EMAIL_1>": "a"}


def test_delete_forgets_values_and_numbers() -> None:
    vault = InMemoryVault()
    run(vault.put(SCOPE, "EMAIL", "a"))
    run(vault.delete(SCOPE))
    run(vault.delete(SCOPE))  # deleting twice is fine
    assert load(vault) == {}
    assert run(vault.put(SCOPE, "EMAIL", "b")) == "<EMAIL_1>"


def test_the_loaded_values_are_a_copy() -> None:
    vault = InMemoryVault()
    run(vault.put(SCOPE, "EMAIL", "a"))
    dict(load(vault)).clear()
    loaded = load(vault)
    assert isinstance(loaded, dict)
    loaded.clear()
    assert load(vault) == {"<EMAIL_1>": "a"}


def test_scopes_expire_after_their_last_use() -> None:
    now = 0.0
    vault = InMemoryVault(ttl_seconds=10, clock=lambda: now)
    other = SCOPE._replace(id="s2")
    run(vault.put(SCOPE, "EMAIL", "a"))
    now = 5.0
    run(vault.put(other, "EMAIL", "b"))
    now = 8.0
    run(vault.put(SCOPE, "EMAIL", "a"))  # a repeated value counts as use
    now = 14.9
    assert load(vault) and load(vault, other)
    now = 15.0
    assert load(vault) and not load(vault, other)
    now = 18.0
    assert not load(vault)
    assert not vault._scopes  # the memory is free, too


def test_the_vault_is_the_shared_reader_and_scope() -> None:
    # The Tool Gateway reads values through the shared `VaultReader`, without importing this
    # layer; mypy checks that this vault fits it.
    from eap_contracts import PLACEHOLDER, VaultReader
    from eap_contracts import Scope as SharedScope

    vault = InMemoryVault()
    reader: VaultReader = vault
    token = run(vault.put(SCOPE, "EMAIL", "ana@example.com"))
    assert Scope is SharedScope
    assert re.fullmatch(PLACEHOLDER, token)
    assert run(reader.load(SCOPE)) == {token: "ana@example.com"}
