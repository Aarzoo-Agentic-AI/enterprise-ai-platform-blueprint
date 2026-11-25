"""The request context that the pipeline passes from layer to layer."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from eap_contracts.decision import Action, strongest
from eap_contracts.stages import Outcome, Stage

Role = Literal["system", "user", "assistant", "tool"]

FinishReason = Literal["stop", "length"]
"""Why a reply ended. `stop`: the model was done. `length`: it was cut off by a limit."""


class Message(BaseModel):
    role: Role
    content: str


class Principal(BaseModel):
    """Who is making the request."""

    id: str
    roles: tuple[str, ...] = ()


class Finding(BaseModel):
    """Something a layer noticed, such as `kind="pii", label="EMAIL", count=2`.

    Findings go to the audit log, so they hold types, counts, and scores only:
    never raw prompts, matched text, or restored personal data.
    """

    model_config = ConfigDict(frozen=True)

    layer: str
    kind: str
    label: str = ""
    count: int = Field(default=1, ge=0)
    score: float | None = None


class Usage(BaseModel):
    """Token usage for the request, filled in by the AI Gateway and read by FinOps."""

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    provider: str | None = None
    model: str | None = None
    attempts: int = Field(default=0, ge=0)
    """How many providers the AI Gateway tried. 0 if it wasn't used."""


class LayerResult(BaseModel):
    """One layer run, recorded by the pipeline in `Context.trace`."""

    model_config = ConfigDict(frozen=True)

    layer: str
    stage: Stage
    action: Action
    reasons: tuple[str, ...] = ()
    latency_ms: float = 0.0
    failed: bool = False
    """True if the layer raised an error or timed out and its fail mode was applied."""


class Context(BaseModel):
    """Everything about one request as it moves through the pipeline.

    Layers read it and may change it (and then return a `transform` decision).
    The pipeline, not the layers, appends to `trace` and sets `outcome`.
    """

    request_id: str
    tenant_id: str
    principal: Principal | None = None
    messages: list[Message]
    response: Message | None = None
    stream: bool = False
    usage: Usage = Field(default_factory=Usage)
    finish_reason: FinishReason | None = None
    """Why the model's reply ended. None until it has."""
    findings: list[Finding] = Field(default_factory=list)
    trace: list[LayerResult] = Field(default_factory=list)
    outcome: Outcome | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    """Free-form values for layers to share, keyed by layer name, e.g. `metadata["finops"]`.
    Values must be copyable: each layer gets its own copy. The `pipeline` key is reserved."""

    def add_finding(
        self,
        layer: str,
        kind: str,
        label: str = "",
        count: int = 1,
        score: float | None = None,
    ) -> None:
        self.findings.append(Finding(layer=layer, kind=kind, label=label, count=count, score=score))

    def overall_action(self) -> Action:
        """The strongest action recorded so far (block > transform > flag > allow)."""
        return strongest(result.action for result in self.trace)
