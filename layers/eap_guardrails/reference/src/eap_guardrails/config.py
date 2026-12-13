"""The layer's configuration: which checks run, in which order, and what each finding does."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from eap_guardrails.adapters import (
    AwsBedrockGuardrails,
    AzurePromptShields,
    GcpModelArmor,
)
from eap_guardrails.checks import Category, Check
from eap_guardrails.classifier import Classifier
from eap_guardrails.rules import DeniedTopics, InputRules, OutputRules
from eap_guardrails.schema import check_schema

Direction = Literal["input", "output"]
Action = Literal["block", "flag"]
CheckFactory = Callable[..., Check]
CategoryName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]


def _facing(factory: CheckFactory, direction: Direction) -> CheckFactory:
    """A factory for one direction. The layer sets it; a config can't."""

    def make(**settings: Any) -> Check:
        if "direction" in settings:
            raise TypeError("direction is set by the layer")
        return factory(direction=direction, **settings)

    return make


BUILT_IN: dict[Direction, dict[str, CheckFactory]] = {
    "input": {
        "rules": InputRules,
        "denied_topics": DeniedTopics,
        "classifier": _facing(Classifier, "input"),
        "aws_bedrock_guardrails": _facing(AwsBedrockGuardrails, "input"),
        "azure_prompt_shields": AzurePromptShields,
        "gcp_model_armor": _facing(GcpModelArmor, "input"),
    },
    "output": {
        "rules": OutputRules,
        "classifier": _facing(Classifier, "output"),
        "aws_bedrock_guardrails": _facing(AwsBedrockGuardrails, "output"),
        "gcp_model_armor": _facing(GcpModelArmor, "output"),
    },
}
"""The check types a config can name. The cloud services are stubs."""

# Disguised text alone is no attack, and the rules find it in harmless text too. A decline
# is the model working as meant; the flag makes it visible in the audit log.
FLAG_BY_DEFAULT: frozenset[Category] = frozenset({"obfuscation", "declined"})


class CheckConfig(BaseModel):
    """`type`, `threshold`, and `timeout_ms`; every other setting goes to the check."""

    model_config = ConfigDict(extra="allow", frozen=True)

    type: str
    threshold: float = Field(default=0.5, ge=0, le=1)
    """Verdicts with a lower score are ignored. Rules always score 1."""
    timeout_ms: int | None = Field(default=None, gt=0)


class DirectionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checks: tuple[CheckConfig, ...] = Field(min_length=1)
    timeout_ms: int = Field(default=300, gt=0)
    actions: dict[CategoryName, Action] = Field(default_factory=dict)
    """Per category; `block` unless set, or flagged by default (`obfuscation`)."""

    def action(self, category: Category) -> Action:
        return self.actions.get(category, "flag" if category in FLAG_BY_DEFAULT else "block")

    @model_validator(mode="after")
    def _check(self) -> Self:
        for item in self.checks:
            if item.timeout_ms is not None and item.timeout_ms > self.timeout_ms:
                raise ValueError(f"{item.type}: timeout_ms can't be longer than the layer's")
        return self


class OutputConfig(DirectionConfig):
    window_chars: int = Field(default=400, ge=50, le=100_000)
    """Streams: text is held back until this much is checked, then released."""
    schemas: dict[Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,64}$")], Any] = (
        Field(default_factory=dict)
    )
    """JSON schemas by name. A request names one in `metadata.guardrails.schema`."""

    @model_validator(mode="after")
    def _check_schemas(self) -> Self:
        for name, schema in self.schemas.items():
            check_schema(schema, f"schemas.{name}")
        return self


class GuardrailsConfig(BaseModel):
    # Unknown settings are errors, so a typo can't turn protection off.
    model_config = ConfigDict(extra="forbid", frozen=True)

    input: DirectionConfig | None = None
    output: OutputConfig | None = None
    max_chars: int = Field(default=100_000, gt=0)
    """Longer texts are refused, not skipped."""

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.input is None and self.output is None:
            raise ValueError("configure input, output, or both")
        return self


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    guardrails: GuardrailsConfig


def load_config(path: str | Path) -> GuardrailsConfig:
    """Read a YAML file with one top-level `guardrails:` key."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return _File.model_validate(data).guardrails


class Selected(NamedTuple):
    """A check, with the settings the layer applies to it."""

    check: Check
    threshold: float
    timeout_ms: int | None
    name: str


def build_checks(
    config: DirectionConfig,
    direction: Direction,
    custom: Mapping[str, CheckFactory] | None = None,
) -> list[Selected]:
    """Create the checks named in the config, in its order.

    The config can only name checks that code has registered: the built-in ones, and those in
    `custom`. So a config file can't load arbitrary code.
    """
    custom = custom or {}
    built_in = BUILT_IN[direction]
    repeated = sorted({name for names in BUILT_IN.values() for name in names} & custom.keys())
    if repeated:
        raise ValueError(f"custom checks can't replace built-in ones: {', '.join(repeated)}")
    registered = {**built_in, **custom}
    selected = []
    for item in config.checks:
        if item.type not in registered:
            known = ", ".join(sorted(registered))
            raise ValueError(f"unknown {direction} check: {item.type} (known: {known})")
        try:
            check = registered[item.type](**(item.model_extra or {}))
        except (TypeError, ValueError) as error:
            raise ValueError(f"wrong settings for check {item.type}: {error}") from error
        selected.append(Selected(check, item.threshold, item.timeout_ms, item.type))
    return selected
