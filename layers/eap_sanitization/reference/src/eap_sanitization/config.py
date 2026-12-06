"""The layer's configuration: which detectors run, and what replaces the data they find."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from eap_sanitization.adapters import (
    AwsBedrockDetector,
    AwsComprehendDetector,
    AzureLanguageDetector,
)
from eap_sanitization.patterns import RegexDetector
from eap_sanitization.presidio import PresidioDetector
from eap_sanitization.spans import Detector, Selected

Strategy = Literal["tokenize", "mask", "redact"]
Label = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]*$")]
DetectorFactory = Callable[..., Detector]

BUILT_IN: dict[str, DetectorFactory] = {
    "regex": RegexDetector,
    "presidio": PresidioDetector,
    "aws_comprehend": AwsComprehendDetector,
    "aws_bedrock": AwsBedrockDetector,
    "azure_language": AzureLanguageDetector,
}


class DetectorConfig(BaseModel):
    """`type` and `min_score`; every other setting goes to the detector, which checks it."""

    model_config = ConfigDict(extra="allow", frozen=True)

    type: str
    min_score: float = Field(default=0.0, ge=0, le=1)


class SanitizationConfig(BaseModel):
    # Unknown settings are errors, so a typo can't turn protection off.
    model_config = ConfigDict(extra="forbid", frozen=True)

    detectors: tuple[DetectorConfig, ...] = Field(min_length=1)
    strategy: Strategy = "tokenize"
    per_label: dict[Label, Strategy] = Field(default_factory=dict)
    scope: Literal["request", "session"] = "request"
    vault_ttl_seconds: int = Field(default=1800, gt=0)
    timeout_ms: int = Field(default=200, gt=0)
    max_chars: int = Field(default=100_000, gt=0)
    """Longer messages are refused, not skipped."""


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sanitization: SanitizationConfig


def load_config(path: str | Path) -> SanitizationConfig:
    """Read a YAML file with one top-level `sanitization:` key."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return _File.model_validate(data).sanitization


def build_detectors(
    config: SanitizationConfig, custom: Mapping[str, DetectorFactory] | None = None
) -> list[Selected]:
    """Create the detectors named in the config.

    The config can only name detectors that code has registered: the built-in ones, and
    those in `custom`. So a config file can't load arbitrary code.
    """
    custom = custom or {}
    repeated = sorted(BUILT_IN.keys() & custom.keys())
    if repeated:
        raise ValueError(f"custom detectors can't replace built-in ones: {', '.join(repeated)}")
    registered = {**BUILT_IN, **custom}
    selected = []
    for item in config.detectors:
        if item.type not in registered:
            known = ", ".join(sorted(registered))
            raise ValueError(f"unknown detector: {item.type} (known: {known})")
        try:
            detector = registered[item.type](**(item.model_extra or {}))
        except TypeError as error:
            raise ValueError(f"wrong settings for detector {item.type}: {error}") from error
        selected.append(Selected(detector, item.min_score))
    return selected
