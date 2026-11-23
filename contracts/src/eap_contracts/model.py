"""The model call: what the pipeline, the AI Gateway, and providers agree on."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from eap_contracts.context import Context, Message, Usage


class Completion(BaseModel):
    """A model's full reply and the tokens it used."""

    model_config = ConfigDict(frozen=True)

    text: str
    usage: Usage = Field(default_factory=Usage)


@runtime_checkable
class Provider(Protocol):
    """One model provider. It receives messages only, never the tenant or metadata."""

    name: str

    async def complete(self, messages: Sequence[Message]) -> Completion: ...


@runtime_checkable
class ModelCall(Protocol):
    """The pipeline's `call` step, such as the AI Gateway.

    It gets the whole context because routing and rate limits depend on the tenant.
    """

    name: str

    async def call(self, context: Context) -> Completion: ...
