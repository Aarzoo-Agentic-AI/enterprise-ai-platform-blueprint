"""Streams one reply through the `post` layers (see adr/0004)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from time import perf_counter

from eap_contracts import (
    Action,
    Context,
    Decision,
    Layer,
    LayerResult,
    Message,
    StreamChunk,
    StreamingLayer,
    ToolCall,
    strongest,
)
from eap_pipeline.layers import adopt, blocked, failure, logger
from eap_pipeline.state import Run, call_failed, elapsed_ms, finish

_CLOSE_TIMEOUT_S = 1.0

Source = AsyncGenerator[StreamChunk, None]
OpenSource = Callable[[], Source]


class _Stopped(Exception):
    """The stream ended early; `run.outcome` says why."""


@dataclass
class _Step:
    """One streaming layer during one stream."""

    layer: StreamingLayer
    actions: list[Action] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    failed: bool = False

    def record(self, decision: Decision, latency_ms: float) -> None:
        self.actions.append(decision.action)
        self.reasons.extend(r for r in decision.reasons if r not in self.reasons)
        self.latency_ms += latency_ms

    def result(self) -> LayerResult:
        """One trace entry for the whole stream, not one per chunk."""
        return LayerResult(
            layer=self.layer.name,
            stage=self.layer.stage,
            action=strongest(self.actions),
            reasons=tuple(self.reasons),
            latency_ms=round(self.latency_ms, 2),
            failed=self.failed,
        )


async def stream_reply(
    run: Run, name: str, open_source: OpenSource, timeout_ms: int, post: Sequence[Layer]
) -> AsyncGenerator[str, None]:
    """Yield the checked reply piece by piece, then set `run.outcome`."""
    # Layers stream until the first one that can't. From there on, the reply is buffered.
    steps: list[_Step] = []
    for layer in post:
        if not isinstance(layer, StreamingLayer):
            break
        steps.append(_Step(layer))
    buffered = post[len(steps) :]

    run.model_ms, run.stream_complete = 0.0, False
    reader = _ModelReader(run, name, open_source, timeout_ms)
    passed: list[str] = []
    try:
        while (chunk := await reader.next()) is not None:
            if text := await _through(run, steps, chunk.text):
                passed.append(text)
                if not buffered:
                    yield text
        if reader.tool_calls:
            # Tool calls come whole, so the streaming layers check them in `flush`.
            run.context.response = Message(
                role="assistant", content="", tool_calls=tuple(reader.tool_calls)
            )
        for number, step in enumerate(steps):
            held = await _flush(run, step)
            if text := await _through(run, steps[number + 1 :], held):
                passed.append(text)
                if not buffered:
                    yield text
    except _Stopped:
        return
    finally:
        await finish(_end(run, reader, steps, passed))

    if buffered:
        if await blocked(run, buffered):
            run.outcome = "blocked"
            return
        if run.context.response is not None and run.context.response.content:
            yield run.context.response.content
    run.allow()


async def _end(run: Run, reader: _ModelReader, steps: list[_Step], passed: list[str]) -> None:
    await reader.close()
    run.context.trace.extend(step.result() for step in steps if step.actions)
    if passed or run.stream_complete or reader.tool_calls:
        run.context.response = Message(
            role="assistant", content="".join(passed), tool_calls=tuple(reader.tool_calls)
        )


class _ModelReader:
    """Reads the model's chunks. The time limit covers waiting for the model only, not the
    time the layers or the client take."""

    def __init__(self, run: Run, name: str, open_source: OpenSource, timeout_ms: int) -> None:
        self._run = run
        self._name = name
        self._open = open_source
        self._timeout_ms = timeout_ms
        self._source: Source | None = None
        self.tool_calls: list[ToolCall] = []

    async def next(self) -> StreamChunk | None:
        run = self._run
        waited = run.model_ms or 0.0
        started = perf_counter()
        timer = asyncio.timeout(max(self._timeout_ms - waited, 0) / 1000)
        try:
            async with timer:
                if self._source is None:
                    self._source = self._open()
                chunk = await anext(self._source, None)
            if chunk is not None and not isinstance(chunk, StreamChunk):
                raise TypeError("stream must yield StreamChunk")
        except Exception as exc:
            run.outcome, run.error = call_failed(exc, timed_out=timer.expired())
            # The exception text may contain prompt content, so only its type is logged.
            logger.warning("%s: %s (%s)", self._name, run.error, type(exc).__name__)
            raise _Stopped from None
        finally:
            run.model_ms = waited + elapsed_ms(started)
        if chunk is None:
            run.stream_complete = True
            run.context.finish_reason = run.context.finish_reason or "stop"
            return None
        if chunk.usage is not None:
            run.context.usage = chunk.usage
        self.tool_calls.extend(chunk.tool_calls)
        if chunk.finish_reason is not None:
            run.context.finish_reason = chunk.finish_reason
        return chunk

    async def close(self) -> None:
        """Stop the model, so a stream that ended early doesn't keep generating."""
        if self._source is None:
            return
        try:
            async with asyncio.timeout(_CLOSE_TIMEOUT_S):
                await self._source.aclose()
        except Exception as exc:
            logger.warning("%s: close failed (%s)", self._name, type(exc).__name__)


async def _through(run: Run, steps: Sequence[_Step], text: str) -> str:
    """Pass text through the layers. A layer that holds everything back ends the chain."""
    for step in steps:
        if not text:
            break
        text = await _chunk(run, step, text)
    return text


async def _chunk(run: Run, step: _Step, text: str) -> str:
    if step.failed:
        return text
    chunk = text
    checked = await _call(run, step, lambda layer, context: layer.process_chunk(context, chunk))
    if checked is not None:
        return checked
    # It failed open. Release what it was holding back, so the reply isn't missing a piece,
    # then pass the rest of the reply through without it.
    held = await _call(run, step, lambda layer, context: layer.flush(context))
    return (held or "") + text


async def _flush(run: Run, step: _Step) -> str:
    if step.failed:
        return ""
    return await _call(run, step, lambda layer, context: layer.flush(context)) or ""


async def _call(
    run: Run,
    step: _Step,
    method: Callable[[StreamingLayer, Context], Awaitable[tuple[str, Decision]]],
) -> str | None:
    """Call one streaming method. Returns None if the layer failed open."""
    layer = step.layer
    started = perf_counter()
    timer = asyncio.timeout(layer.timeout_ms / 1000)
    text: str | None = None
    try:
        # As for `process`: a copy, so a failed call leaves nothing half-changed.
        own = run.context.model_copy(deep=True)
        async with timer:
            text, decision = await method(layer, own)
        if not isinstance(text, str) or not isinstance(decision, Decision):
            raise TypeError("streaming methods must return (str, Decision)")
        run.context = adopt(run.context, own)
    except Exception as exc:
        text = None
        step.failed = True
        decision = failure(layer, exc, timed_out=timer.expired())
    step.record(decision, elapsed_ms(started))
    if decision.blocks:
        run.outcome = "blocked"
        raise _Stopped
    return text
