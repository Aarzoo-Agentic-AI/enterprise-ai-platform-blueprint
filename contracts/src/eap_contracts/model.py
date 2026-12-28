"""The model call: what the pipeline, the AI Gateway, and providers agree on."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from eap_contracts.context import Context, FinishReason, Message, Usage
from eap_contracts.tools import ToolCall, ToolSpec

ProviderErrorKind = Literal["unavailable", "rate_limited", "auth", "invalid", "refused"]
"""`unavailable`: can't connect, server error, overloaded. `rate_limited`: too many requests.
`auth`: our key was rejected. `invalid`: a bad request, or too long for the model.
`refused`: refused for safety reasons."""


class ProviderError(Exception):
    """A provider's failure, by kind only: its own error text can repeat the prompt."""

    def __init__(self, kind: ProviderErrorKind) -> None:
        super().__init__(kind)
        self.kind: ProviderErrorKind = kind


class Completion(BaseModel):
    """A model's full reply and the tokens it used. A reply that asks for tool calls has them
    in `tool_calls`, usually with `finish_reason` `tool_calls`, and may have text too."""

    model_config = ConfigDict(frozen=True)

    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = Field(default_factory=Usage)
    finish_reason: FinishReason = "stop"


class StreamChunk(BaseModel):
    """A piece of a streamed reply.

    `usage` is the total so far, and the last one sent counts. Send it as early as the
    provider allows: if the stream is stopped early, a later one is never read.
    `finish_reason` comes with the last chunk; a stream without one counts as `stop`.

    `tool_calls` are whole calls only: a provider puts the pieces of a call's arguments
    together before it sends the call, so every layer sees whole arguments.
    """

    model_config = ConfigDict(frozen=True)

    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage | None = None
    finish_reason: FinishReason | None = None


@runtime_checkable
class Provider(Protocol):
    """One model provider. It receives messages and the tools the model may call, never the
    tenant or metadata. A provider that can't call tools raises `ProviderError("invalid")`
    when it is given some."""

    name: str

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion: ...


@runtime_checkable
class StreamingProvider(Provider, Protocol):
    """A provider that can also stream. `stream` is an async generator (`async def` + `yield`)."""

    def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]: ...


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
