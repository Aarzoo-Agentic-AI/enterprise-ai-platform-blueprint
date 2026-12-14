"""`evaluation.yaml`: the suites a solution's release must pass, and their known failures."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
CheckId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,127}$")]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


class SuiteConfig(BaseModel):
    """`source` and `file`; settings for the source go next to them, such as `direction`."""

    model_config = ConfigDict(extra="allow", frozen=True)

    source: Name
    file: str
    """Relative to the repository root, and inside it."""
    checks: tuple[Name, ...] | None = None
    """Without it, the checks the source names."""
    known_failures: dict[CheckId, Reason] = Field(default_factory=dict)
    """Check ID: why it fails. Every other check must pass."""

    @property
    def settings(self) -> dict[str, Any]:
        return dict(self.model_extra or {})


class EvaluationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    suites: dict[Name, SuiteConfig] = Field(min_length=1)


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation: EvaluationConfig


def load_config(path: str | Path) -> EvaluationConfig:
    """Read a YAML file with one top-level `evaluation:` key."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return _File.model_validate(data).evaluation


def data_file(root: Path, name: str) -> Path:
    """A suite's file, which must be inside the repository: a config can't read elsewhere."""
    base = root.resolve()
    file = (base / name).resolve()
    if not file.is_relative_to(base):
        raise ValueError(f"suite file outside the repository: {name}")
    if not file.is_file():
        raise ValueError(f"suite file not found: {name}")
    return file
