"""Identity & Access: interface stub."""

from eap_identity.layer import Authenticator, NotAuthenticated, OidcAuthenticator

__all__ = ["Authenticator", "NotAuthenticated", "OidcAuthenticator"]
