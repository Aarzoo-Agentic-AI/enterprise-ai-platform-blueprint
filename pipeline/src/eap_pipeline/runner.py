"""Runs one request through the pipeline: pre, model call, post, finally (see adr/0002)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Iterable
from contextlib import aclosing
from time import perf_counter
from types import TracebackType
from typing import Self

from eap_contracts import (
    Completion,
    Context,
    Layer,
    Message,
    ModelCall,
    Outcome,
    Stage,
    StreamChunk,
    StreamingCall,
)
from eap_pipeline.call import as_stream
from eap_pipeline.config import PipelineConfig
from eap_pipeline.layers import blocked, logger, run_layer
from eap_pipeline.state import PipelineResult, Run, call_failed, elapsed_ms, finish
from eap_pipeline.streaming import stream_reply


class PipelineSetupError(ValueError):
    """The configuration doesn't match the layers it was given."""


class Pipeline:
    """Runs the configured layers. Safe to share between concurrent requests."""

    def __init__(self, config: PipelineConfig, layers: Iterable[Layer], call: ModelCall) -> None:
        by_name: dict[str, Layer] = {}
        for layer in layers:
            if layer.name in by_name:
                raise PipelineSetupError(f"two layers are named {layer.name!r}")
            if layer.timeout_ms <= 0:
                raise PipelineSetupError(f"layer {layer.name!r} needs a timeout_ms above 0")
            by_name[layer.name] = layer
        if call.name != config.call:
            raise PipelineSetupError(f"config calls {config.call!r}, but got {call.name!r}")
        self._config = config
        self._call = call
        self._pre = _pick(config.pre, "pre", by_name)
        self._post = _pick(config.post, "post", by_name)
        self._finally = _pick(config.finally_, "finally", by_name)

    async def run(self, context: Context) -> PipelineResult:
        """Run the request and return the whole reply."""
        run = Run.start(context, stream=False)
        try:
            await self._main(run)
        except asyncio.CancelledError:
            run.error = "cancelled"
            raise
        finally:
            await finish(self._finally_stage(run))
        return self._result(run)

    def stream(self, context: Context) -> PipelineStream:
        """Run the request and stream the reply:

        async with pipeline.stream(context) as stream:
            async for text in stream:
                send(text)
        result = stream.result
        """
        return PipelineStream(self, Run.start(context, stream=True))

    async def _main(self, run: Run) -> None:
        if await blocked(run, self._pre):
            run.outcome = "blocked"
        elif await self._call_model(run):
            if await blocked(run, self._post):
                run.outcome = "blocked"
            else:
                run.allow()

    async def _call_model(self, run: Run) -> bool:
        started = perf_counter()
        timer = asyncio.timeout(self._config.call_timeout_ms / 1000)
        try:
            async with timer:
                completion = await self._call.call(run.context.model_copy(deep=True))
            if not isinstance(completion, Completion):
                raise TypeError("call must return a Completion")
        except Exception as exc:
            run.outcome, run.error = call_failed(exc, timed_out=timer.expired())
            # The exception text may contain prompt content, so only its type is logged.
            logger.warning("%s: %s (%s)", self._call.name, run.error, type(exc).__name__)
            return False
        finally:
            run.model_ms = elapsed_ms(started)
        run.context.response = Message(
            role="assistant", content=completion.text, tool_calls=completion.tool_calls
        )
        run.context.usage = completion.usage
        run.context.finish_reason = completion.finish_reason
        return True

    async def _stream_text(self, run: Run) -> AsyncGenerator[str, None]:
        sent = False
        try:
            if await blocked(run, self._pre):
                run.outcome = "blocked"
            else:
                reply = stream_reply(
                    run,
                    self._call.name,
                    lambda: self._open_stream(run),
                    self._config.call_timeout_ms,
                    self._post,
                )
                async with aclosing(reply):
                    async for text in reply:
                        sent = True
                        yield text
            if run.outcome != "allowed":
                # Text already sent can't be recalled, so the message follows it.
                yield ("\n\n" if sent else "") + self._result(run).reply
        except (asyncio.CancelledError, GeneratorExit):
            if run.outcome is None:
                run.error = "cancelled"
            raise
        finally:
            await finish(self._finally_stage(run))

    def _open_stream(self, run: Run) -> AsyncGenerator[StreamChunk, None]:
        context = run.context.model_copy(deep=True)
        if isinstance(self._call, StreamingCall):
            return self._call.stream(context)
        return as_stream(self._call.call(context))

    async def _finally_stage(self, run: Run) -> None:
        # Only a run that reached the end is `allowed`; anything unexpected is `error`.
        run.context.outcome = run.outcome = run.outcome or "error"
        run.context.metadata["pipeline"] = {
            "total_ms": elapsed_ms(run.started),
            "model_ms": None if run.model_ms is None else round(run.model_ms, 2),
            "stream_complete": run.stream_complete,
            "error": run.error,
        }
        for layer in self._finally:
            await run_layer(run, layer)

    def _result(self, run: Run) -> PipelineResult:
        if run.outcome == "allowed" and run.reply is not None:
            return PipelineResult("allowed", 200, run.reply, run.context, tool_calls=run.tool_calls)
        config = self._config
        answer = config.on_block if run.outcome == "blocked" else config.on_error
        return PipelineResult(
            run.outcome or "error", answer.status, config.message(answer), run.context, run.error
        )


class PipelineStream:
    """One streamed reply. Use it with `async with`, which makes sure the model is stopped
    and the `finally` stage runs, even if the client leaves early.

    Send the client every text it yields; on a block or error the last one is the configured
    message. `result` is available after the `async with` block.
    """

    def __init__(self, pipeline: Pipeline, run: Run) -> None:
        self._pipeline = pipeline
        self._run = run
        self._text: AsyncGenerator[str, None] | None = None
        self._result: PipelineResult | None = None

    async def __aenter__(self) -> Self:
        if self._text is not None:
            raise RuntimeError("a stream can be used only once")
        self._text = self._pipeline._stream_text(self._run)
        return self

    def __aiter__(self) -> AsyncIterator[str]:
        if self._text is None:
            raise RuntimeError("use `async with pipeline.stream(context) as stream:`")
        return self._text

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._text is None:
            return
        try:
            await self._text.aclose()
            if self._run.outcome is None:
                # The client left before reading anything, so nothing has run yet.
                self._run.error = "cancelled"
                await finish(self._pipeline._finally_stage(self._run))
        finally:
            self._result = self._pipeline._result(self._run)

    @property
    def outcome(self) -> Outcome | None:
        """How the request ended, or None while it is running. It is set before the configured
        message is sent, so a caller can tell that text from the model's."""
        return self._run.outcome

    @property
    def result(self) -> PipelineResult:
        if self._result is None:
            raise RuntimeError("the result is available after the `async with` block")
        return self._result


def _pick(names: tuple[str, ...], stage: Stage, layers: dict[str, Layer]) -> tuple[Layer, ...]:
    for name in names:
        if name not in layers:
            raise PipelineSetupError(f"unknown layer {name!r} in {stage!r}")
        if layers[name].stage != stage:
            raise PipelineSetupError(
                f"layer {name!r} runs in {layers[name].stage!r}, not {stage!r}"
            )
    return tuple(layers[name] for name in names)
