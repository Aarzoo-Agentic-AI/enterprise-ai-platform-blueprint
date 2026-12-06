import asyncio

import pytest

from eap_identity import Authenticator, OidcAuthenticator


def make() -> OidcAuthenticator:
    return OidcAuthenticator(issuer="https://login.example.com", audience="ai-platform")


def test_implements_the_authenticator_interface() -> None:
    assert isinstance(make(), Authenticator)


def test_stub_is_not_implemented_yet() -> None:
    # Replace this test once sign-in is implemented.
    with pytest.raises(NotImplementedError):
        asyncio.run(make().authenticate("token"))
