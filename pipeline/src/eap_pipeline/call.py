"""The simplest model call: one provider, no routing or fallback."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable

from eap_contracts import Completion, Context, Provider, StreamChunk, StreamingProvider


class DirectCall:
    """Calls one provider. Use the AI Gateway layer for routing and fallback."""

    def __init__(self, provider: Provider, name: str = "gateway") -> None:
        self.name: str = name
        self._provider = provider

    async def call(self, context: Context) -> Completion:
        return await self._provider.complete(context.messages, context.tools)

    def stream(self, context: Context) -> AsyncGenerator[StreamChunk, None]:
        if isinstance(self._provider, StreamingProvider):
            return self._provider.stream(context.messages, context.tools)
        return as_stream(self.call(context))


async def as_stream(completion: Awaitable[Completion]) -> AsyncGenerator[StreamChunk, None]:
    """A whole reply as a stream of one piece."""
    whole = await completion
    yield StreamChunk(
        text=whole.text,
        tool_calls=whole.tool_calls,
        usage=whole.usage,
        finish_reason=whole.finish_reason,
    )
