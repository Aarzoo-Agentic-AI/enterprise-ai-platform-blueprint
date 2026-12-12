"""Signed heads of a chain, kept where the host that writes the log can't change them."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from pathlib import Path
from typing import Annotated, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

CHAIN = re.compile(r"[a-z0-9][a-z0-9-]{0,95}")
"""Chain names are also folder names, so they are kept to this form."""

Hash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


def canonical(value: object) -> bytes:
    """The bytes that are hashed and signed: JSON, keys sorted, no spaces, UTF-8."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")


class Checkpoint(BaseModel):
    """One signed head: the chain's sequence number and hash at a point in time."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    chain: Annotated[str, StringConstraints(pattern=f"^{CHAIN.pattern}$")]
    seq: int = Field(ge=1)
    hash: Hash
    time: str
    key_id: str
    signature: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{2,1024}$")]

    @classmethod
    def signed(cls, signer: Signer, chain: str, seq: int, hash: str, time: str) -> Checkpoint:
        unsigned = {"chain": chain, "seq": seq, "hash": hash, "time": time}
        message = canonical({**unsigned, "key_id": signer.key_id})
        return cls(**unsigned, key_id=signer.key_id, signature=signer.sign(message).hex())

    def message(self) -> bytes:
        return canonical(self.model_dump(exclude={"signature"}))

    def valid(self, signer: Signer) -> bool:
        return self.key_id == signer.key_id and signer.verify(
            self.message(), bytes.fromhex(self.signature)
        )

    def to_json(self) -> bytes:
        return canonical(self.model_dump())


@runtime_checkable
class Signer(Protocol):
    key_id: str

    def sign(self, message: bytes) -> bytes: ...

    def verify(self, message: bytes, signature: bytes) -> bool: ...


class HmacSigner:
    """HMAC-SHA256. Runs offline with the standard library; verifiers need the same key.

    In production, sign with an asymmetric key in a KMS or HSM instead, so the host can ask
    for signatures without being able to read the key, and verifiers need only the public key.
    """

    MIN_KEY_BYTES = 32

    def __init__(self, key: bytes) -> None:
        if len(key) < self.MIN_KEY_BYTES:
            raise ValueError(f"the signing key must have at least {self.MIN_KEY_BYTES} bytes")
        self._key = key
        # A fingerprint, so `verify` can tell another key's checkpoints from forged ones.
        self.key_id = "hmac-sha256:" + hashlib.sha256(b"eap-audit-key-id" + key).hexdigest()[:16]

    @classmethod
    def from_env(cls, name: str) -> HmacSigner:
        """The key from the environment variable `name`; never from a config file."""
        value = os.environ.get(name)
        if not value:
            raise ValueError(f"set the environment variable {name} to the audit signing key")
        return cls(value.encode("utf-8"))

    def sign(self, message: bytes) -> bytes:
        return hmac.new(self._key, message, hashlib.sha256).digest()

    def verify(self, message: bytes, signature: bytes) -> bool:
        return hmac.compare_digest(self.sign(message), signature)


@runtime_checkable
class CheckpointStore(Protocol):
    def put(self, checkpoint: Checkpoint) -> None:
        """Keep one signed head. Must never overwrite or delete one."""

    def heads(self, chain: str) -> list[Checkpoint]:
        """All stored heads of a chain, by sequence number."""

    def chains(self) -> list[str]:
        """The chains that have heads, so a chain whose records are gone is noticed."""


class LocalCheckpoints:
    """One file per head, in a folder: a stand-in for storage the host can't change.

    On the same host as the log, it only catches mistakes. In production, use write-once
    storage or a separate service; see extension-points.md.
    """

    def __init__(self, directory: str | Path) -> None:
        self._folder = Path(directory)

    def put(self, checkpoint: Checkpoint) -> None:
        folder = self._folder / checkpoint.chain
        folder.mkdir(parents=True, exist_ok=True)
        # "x": fails if the file exists, so a head is never overwritten.
        with (folder / f"{checkpoint.seq:012d}.json").open("xb") as file:
            file.write(checkpoint.to_json())
            file.flush()
            os.fsync(file.fileno())

    def heads(self, chain: str) -> list[Checkpoint]:
        folder = self._folder / chain
        if not CHAIN.fullmatch(chain) or not folder.is_dir():
            return []
        heads = [
            Checkpoint.model_validate_json(path.read_bytes()) for path in folder.glob("*.json")
        ]
        return sorted(heads, key=lambda head: head.seq)

    def chains(self) -> list[str]:
        if not self._folder.is_dir():
            return []
        return sorted(
            p.name for p in self._folder.iterdir() if p.is_dir() and CHAIN.fullmatch(p.name)
        )
