"""The pipeline's `call` step: sends a request to a target of its route, with fallback.

The rules are in design.md ("Fallback rules"). They aren't swappable on purpose.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Protocol

from eap_contracts import (
    Completion,
    Context,
    Message,
    Provider,
    ProviderError,
    StreamChunk,
    StreamingProvider,
    ToolSpec,
    Usage,
)
from eap_gateway.config import GatewayConfig

logger = logging.getLogger("eap_gateway")

# An outage, so another target may work. Anything else ends the request: a refusal must not
# turn into trying models until one agrees, and an unknown error may be a bug.
FALLBACK_KINDS = {"unavailable", "rate_limited", "auth"}

_CLOSE_TIMEOUT_S = 1.0


class RouteNotAllowed(Exception):
    """The route is unknown, or the tenant may not use it."""


class NoTargetAvailable(Exception):
    """Every target of the route was tried, and none answered."""


class Router(Protocol):
    async def order(self, context: Context, targets: Sequence[str]) -> Sequence[str]:
        """The targets to try, in order. It may reorder or leave out, but not add."""
        ...


class ConfiguredOrder:
    async def order(self, context: Context, targets: Sequence[str]) -> Sequence[str]:
        return targets


class _TryNext(Exception):
    """This target failed in a way that allows the next one."""


class Gateway:
    """Safe to share between concurrent requests."""

    def __init__(
        self,
        config: GatewayConfig,
        providers: Mapping[str, Provider],
        router: Router | None = None,
        name: str = "gateway",
    ) -> None:
        missing = sorted(config.targets.keys() - providers.keys())
        unknown = sorted(providers.keys() - config.targets.keys())
        if missing or unknown:
            raise ValueError(f"targets without a provider: {missing}; not in config: {unknown}")
        self.name: str = name
        self._config = config
        self._providers = dict(providers)
        self._router = router or ConfiguredOrder()

    async def call(self, context: Context) -> Completion:
        for attempt, target in enumerate(await self._targets(context), start=1):
            try:
                async with self._attempt(target):
                    completion = await self._providers[target].complete(
                        _copy(context), context.tools
                    )
                    if not isinstance(completion, Completion):
                        raise TypeError("a provider must return a Completion")
            except _TryNext:
                continue
            return completion.model_copy(update={"usage": _counted(completion.usage, attempt)})
        raise NoTargetAvailable

    async def stream(self, context: Context) -> AsyncGenerator[StreamChunk, None]:
        for attempt, target in enumerate(await self._targets(context), start=1):
            source = _open(self._providers[target], _copy(context), context.tools)
            try:
                try:
                    async with self._attempt(target):
                        chunks = await _until_text(source)
                except _TryNext:
                    continue
                # From here on there is no fallback: two models' texts must not be mixed.
                for chunk in chunks:
                    yield _with_attempts(chunk, attempt)
                async for chunk in source:
                    yield _with_attempts(chunk, attempt)
                return
            finally:
                await _close(source, target)
        raise NoTargetAvailable

    async def _targets(self, context: Context) -> Sequence[str]:
        # Also checked by `gateway.admit`, but a pipeline can be configured without it.
        route = self._config.route_for(context)
        if route is None:
            raise RouteNotAllowed
        chosen = await self._router.order(context.model_copy(deep=True), route.targets)
        if not chosen or len(set(chosen)) != len(chosen) or not set(chosen) <= set(route.targets):
            raise ValueError("the router must choose from the route's own targets")
        return chosen

    @asynccontextmanager
    async def _attempt(self, target: str) -> AsyncGenerator[None, None]:
        """Apply the target's time limit and the fallback rules."""
        timer = asyncio.timeout(self._config.targets[target].timeout_ms / 1000)
        try:
            async with timer:
                yield
        except TimeoutError:
            if not timer.expired():
                raise  # not our limit: an unknown error
            logger.warning("%s: timeout", target)
            raise _TryNext from None
        except ProviderError as error:
            # An operator must act on a rejected key, although the user may not notice.
            level = logging.ERROR if error.kind == "auth" else logging.WARNING
            logger.log(level, "%s: %s", target, error.kind)
            if error.kind not in FALLBACK_KINDS:
                raise
            raise _TryNext from None


def _copy(context: Context) -> list[Message]:
    # Each target gets its own messages, so one that failed can't have changed them.
    return [message.model_copy() for message in context.messages]


def _counted(usage: Usage, attempts: int) -> Usage:
    return usage.model_copy(update={"attempts": attempts})


def _with_attempts(chunk: StreamChunk, attempts: int) -> StreamChunk:
    if chunk.usage is None:
        return chunk
    return chunk.model_copy(update={"usage": _counted(chunk.usage, attempts)})


def _open(
    provider: Provider, messages: list[Message], tools: Sequence[ToolSpec]
) -> AsyncGenerator[StreamChunk, None]:
    if isinstance(provider, StreamingProvider):
        return provider.stream(messages, tools)
    return _as_stream(provider, messages, tools)


async def _as_stream(
    provider: Provider, messages: list[Message], tools: Sequence[ToolSpec]
) -> AsyncGenerator[StreamChunk, None]:
    whole = await provider.complete(messages, tools)
    yield StreamChunk(
        text=whole.text,
        tool_calls=whole.tool_calls,
        usage=whole.usage,
        finish_reason=whole.finish_reason,
    )


async def _until_text(source: AsyncGenerator[StreamChunk, None]) -> list[StreamChunk]:
    """The chunks up to the first one with text or tool calls, which may be preceded by usage
    only."""
    chunks: list[StreamChunk] = []
    async for chunk in source:
        if not isinstance(chunk, StreamChunk):
            raise TypeError("a provider must stream StreamChunk")
        chunks.append(chunk)
        if chunk.text or chunk.tool_calls:
            break
    return chunks


async def _close(source: AsyncGenerator[StreamChunk, None], target: str) -> None:
    """Stop the model. A problem here must not hide the reply or the next target."""
    try:
        async with asyncio.timeout(_CLOSE_TIMEOUT_S):
            await source.aclose()
    except Exception as error:
        logger.warning("%s: close failed (%s)", target, type(error).__name__)
