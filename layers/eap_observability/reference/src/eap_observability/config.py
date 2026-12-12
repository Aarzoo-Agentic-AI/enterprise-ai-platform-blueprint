"""The layer's configuration: how chains are named and how often they are checkpointed.

Where the log and the checkpoints are kept is passed in code, never named in the file, so a
config change can't send the audit log somewhere else. The signing key is never in the file
either: the file names the environment variable that holds it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class _Strict(BaseModel):
    # Unknown settings are errors, so a typo can't turn checkpoints off.
    model_config = ConfigDict(extra="forbid", frozen=True)


class CheckpointSettings(_Strict):
    every_records: int = Field(default=1000, ge=1, le=1_000_000)
    every_seconds: float = Field(default=60.0, gt=0, le=86_400)
    key_env: Annotated[str, StringConstraints(pattern=r"^[A-Z_][A-Z0-9_]{0,63}$")] = "EAP_AUDIT_KEY"
    """The NAME of the environment variable that holds the signing key; never the key."""


class AuditSettings(_Strict):
    chain_prefix: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")]
    """The start of every chain name; the start time and a random part follow."""
    checkpoint: CheckpointSettings = Field(default_factory=CheckpointSettings)


class ObservabilityConfig(_Strict):
    audit: AuditSettings


class _File(_Strict):
    observability: ObservabilityConfig


def load_config(path: str | Path) -> ObservabilityConfig:
    """Read a YAML file with one top-level `observability:` key."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return _File.model_validate(data).observability
