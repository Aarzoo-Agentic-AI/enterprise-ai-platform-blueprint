"""The model call: what the pipeline, the AI Gateway, and providers agree on."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from eap_contracts.context import Context, Message, Usage


class Completion(BaseModel):
    """A model's full reply and the tokens it used."""

    model_config = ConfigDict(frozen=True)

    text: str
    usage: Usage = Field(default_factory=Usage)


class StreamChunk(BaseModel):
    """A piece of a streamed reply.

    `usage` is the total so far, and the last one sent counts. Send it as early as the
    provider allows: if the stream is stopped early, a later one is never read.
    """

    model_config = ConfigDict(frozen=True)

    text: str = ""
    usage: Usage | None = None


@runtime_checkable
class Provider(Protocol):
    """One model provider. It receives messages only, never the tenant or metadata."""

    name: str

    async def complete(self, messages: Sequence[Message]) -> Completion: ...


@runtime_checkable
class StreamingProvider(Provider, Protocol):
    """A provider that can also stream. `stream` is an async generator (`async def` + `yield`)."""

    def stream(self, messages: Sequence[Message]) -> AsyncGenerator[StreamChunk, None]: ...


@runtime_checkable
class ModelCall(Protocol):
    """The pipeline's `call` step, such as the AI Gateway.

    It gets the whole context because routing and rate limits depend on the tenant.
    """

    name: str

    async def call(self, context: Context) -> Completion: ...


@runtime_checkable
class StreamingCall(ModelCall, Protocol):
    """A `call` step that can also stream. Without it, the pipeline streams the whole reply
    as one piece."""

    def stream(self, context: Context) -> AsyncGenerator[StreamChunk, None]: ...
