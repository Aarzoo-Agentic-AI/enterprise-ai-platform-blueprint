"""The pipeline configuration: which layers run, and in what order."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_MESSAGES = {
    "policy_violation": "This request can't be completed because it goes against a usage policy.",
    "model_unavailable": "The AI model is unavailable right now. Please try again later.",
}


class _Strict(BaseModel):
    # Unknown keys are errors, so a typo can't silently drop a safety layer.
    model_config = ConfigDict(extra="forbid", frozen=True)


class ClientResponse(_Strict):
    """What the client gets when the request is blocked or fails."""

    status: int
    message_template: str


class PipelineConfig(_Strict):
    pre: tuple[str, ...] = ()
    call: str
    post: tuple[str, ...] = ()
    finally_: tuple[str, ...] = Field(default=(), alias="finally")
    call_timeout_ms: int = Field(default=30_000, gt=0)
    on_block: ClientResponse = ClientResponse(status=403, message_template="policy_violation")
    on_error: ClientResponse = ClientResponse(status=502, message_template="model_unavailable")
    messages: dict[str, str] = Field(default_factory=dict)
    """Extra or replacement message templates, by name."""

    @model_validator(mode="after")
    def _check(self) -> Self:
        counts = Counter([*self.pre, *self.post, *self.finally_])
        repeated = sorted(name for name, count in counts.items() if count > 1)
        if repeated:
            raise ValueError(f"layers listed more than once: {', '.join(repeated)}")
        for response in (self.on_block, self.on_error):
            if response.message_template not in {**DEFAULT_MESSAGES, **self.messages}:
                raise ValueError(f"unknown message template: {response.message_template}")
        return self

    def message(self, response: ClientResponse) -> str:
        return {**DEFAULT_MESSAGES, **self.messages}[response.message_template]


class _File(_Strict):
    pipeline: PipelineConfig


def load_config(path: str | Path) -> PipelineConfig:
    """Read a YAML file with one top-level `pipeline:` key."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return _File.model_validate(data).pipeline
