"""Identity & Access: an interface stub.

Not a pipeline layer. It runs at the edge, before the pipeline, and its result is
`Context.principal`, which every layer reads. Text in the request can never change it. The AI
Gateway's HTTP service already does this for API keys; this layer adds sign-in tokens (OIDC)
and service accounts.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from eap_contracts import Principal


class NotAuthenticated(Exception):
    """The credential is missing, invalid, or expired. Says which, never the credential."""


@runtime_checkable
class Authenticator(Protocol):
    async def authenticate(self, credential: str) -> Principal: ...


class OidcAuthenticator:
    """Checks a signed token from the identity provider and maps its groups to roles."""

    def __init__(self, issuer: str, audience: str) -> None:
        self.issuer = issuer
        self.audience = audience

    async def authenticate(self, credential: str) -> Principal:
        raise NotImplementedError("TODO(extension): implement Identity & Access")
