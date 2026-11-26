"""Who is calling the HTTP service: API keys, stored as hashes.

Make a key with `python -m eap_gateway.keys`.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Protocol, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(min_length=1)]
KeyHash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Caller(BaseModel):
    """What a key stands for: one application of one tenant."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: Name
    principal_id: Name
    may_send_system: bool = False
    """Allows `system` and `developer` messages, which Sanitization doesn't scan."""


class KeyStore(Protocol):
    async def find(self, key_hash: str) -> Caller | None: ...


class InMemoryKeys:
    """Callers by the SHA-256 hash of their key."""

    def __init__(self, callers: Mapping[str, Caller]) -> None:
        self._callers = dict(callers)

    async def find(self, key_hash: str) -> Caller | None:
        return self._callers.get(key_hash)


class _Entry(Caller):
    hash: KeyHash


class _File(BaseModel):
    # A real key pasted here by mistake must not appear in the startup error.
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    keys: tuple[_Entry, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if len({entry.hash for entry in self.keys}) != len(self.keys):
            raise ValueError("a key is listed twice")
        return self


def load_keys(path: str | Path) -> InMemoryKeys:
    """Read a YAML file with one top-level `keys:` list. It holds hashes, never keys."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    entries = _File.model_validate(data).keys
    return InMemoryKeys(
        {entry.hash: Caller(**entry.model_dump(exclude={"hash"})) for entry in entries}
    )


def new_key() -> str:
    """A long random key. A plain hash is safe for these, but not for passwords."""
    return f"eap_{secrets.token_urlsafe(32)}"


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


if __name__ == "__main__":
    _key = new_key()
    print(f"Key, shown once, for the application: {_key}")
    print(f"Hash, for keys.yaml:                  {hash_key(_key)}")
