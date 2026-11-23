"""Runs one request through the pipeline: pre, model call, post, finally (see adr/0002)."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Coroutine, Iterable
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Literal

from eap_contracts import (
    LAYER_ERROR,
    LAYER_TIMEOUT,
    Action,
    Completion,
    Context,
    Decision,
    Layer,
    LayerResult,
    Message,
    ModelCall,
    Outcome,
    Stage,
    Usage,
)
from eap_pipeline.config import PipelineConfig

logger = logging.getLogger("eap_pipeline")

RunError = Literal["model_error", "model_timeout", "no_response", "cancelled"]


class PipelineSetupError(ValueError):
    """The configuration doesn't match the layers it was given."""


@dataclass(frozen=True)
class PipelineResult:
    outcome: Outcome
    status: int
    reply: str
    """The only text the client may see. On a block or error it is the configured message."""
    context: Context
    """Internal: can hold the model's blocked reply or restored personal data."""
    error: RunError | None = None


@dataclass
class _Run:
    """The state of one request."""

    context: Context
    started: float = field(default_factory=perf_counter)
    model_ms: float | None = None
    reply: str | None = None
    error: RunError | None = None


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
        # Work on a copy with the pipeline-owned fields cleared, so callers can reuse a context.
        run = _Run(
            context.model_copy(
                deep=True,
                update={
                    "response": None,
                    "usage": Usage(),
                    "findings": [],
                    "trace": [],
                    "outcome": None,
                },
            )
        )
        # Only a run that reaches the end is `allowed`; anything unexpected is `error`.
        outcome: Outcome = "error"
        try:
            outcome = await self._main(run)
        except asyncio.CancelledError:
            run.error = "cancelled"
            raise
        finally:
            run.context.outcome = outcome
            await _finish(self._finally_stage(run))
        return self._result(run, outcome)

    async def _main(self, run: _Run) -> Outcome:
        if await self._blocked(run, self._pre):
            return "blocked"
        if not await self._call_model(run):
            return "error"
        if await self._blocked(run, self._post):
            return "blocked"
        if run.context.response is None:
            run.error = "no_response"
            return "error"
        # Fixed here, so a `finally` layer can't change a reply that has passed every check.
        run.reply = run.context.response.content
        return "allowed"

    async def _blocked(self, run: _Run, layers: tuple[Layer, ...]) -> bool:
        for layer in layers:
            if (await self._run_layer(run, layer)).blocks:
                return True
        return False

    async def _call_model(self, run: _Run) -> bool:
        started = perf_counter()
        timer = asyncio.timeout(self._config.call_timeout_ms / 1000)
        try:
            async with timer:
                completion = await self._call.call(run.context.model_copy(deep=True))
            if not isinstance(completion, Completion):
                raise TypeError("call must return a Completion")
        except Exception as exc:
            run.error = "model_timeout" if timer.expired() else "model_error"
            # The exception text may contain prompt content, so only its type is logged.
            logger.warning("%s: %s (%s)", self._call.name, run.error, type(exc).__name__)
            return False
        finally:
            run.model_ms = _elapsed_ms(started)
        run.context.response = Message(role="assistant", content=completion.text)
        run.context.usage = completion.usage
        return True

    async def _finally_stage(self, run: _Run) -> None:
        run.context.metadata["pipeline"] = {
            "total_ms": _elapsed_ms(run.started),
            "model_ms": run.model_ms,
            "error": run.error,
        }
        for layer in self._finally:
            await self._run_layer(run, layer)

    async def _run_layer(self, run: _Run, layer: Layer) -> Decision:
        """Run one layer, apply its timeout and fail mode, and record the result."""
        started = perf_counter()
        before = run.context
        failed = False
        timer = asyncio.timeout(layer.timeout_ms / 1000)
        try:
            async with timer:
                after, decision = await _process(layer, before)
            # These fields belong to the pipeline; a layer can't rewrite them.
            run.context = after.model_copy(
                update={
                    "request_id": before.request_id,
                    "tenant_id": before.tenant_id,
                    "trace": before.trace,
                    "outcome": before.outcome,
                }
            )
        except Exception as exc:
            failed = True
            reason = LAYER_TIMEOUT if timer.expired() else LAYER_ERROR
            # The exception text may contain prompt content, so only its type is logged.
            logger.warning("%s: %s (%s)", layer.name, reason, type(exc).__name__)
            closed = layer.fail_mode == "closed"
            decision = Decision.block(reason) if closed else Decision.flag(reason)

        action = decision.action
        if layer.stage == "finally" and decision.blocks:
            # Too late to block: the request has already ended. Keep the reason as a flag.
            action = Action.FLAG
        run.context.trace.append(
            LayerResult(
                layer=layer.name,
                stage=layer.stage,
                action=action,
                reasons=decision.reasons,
                latency_ms=_elapsed_ms(started),
                failed=failed,
            )
        )
        return decision

    def _result(self, run: _Run, outcome: Outcome) -> PipelineResult:
        if run.reply is not None:
            return PipelineResult(outcome, 200, run.reply, run.context)
        config = self._config
        answer = config.on_block if outcome == "blocked" else config.on_error
        return PipelineResult(
            outcome, answer.status, config.message(answer), run.context, run.error
        )


def _pick(names: tuple[str, ...], stage: Stage, layers: dict[str, Layer]) -> tuple[Layer, ...]:
    for name in names:
        if name not in layers:
            raise PipelineSetupError(f"unknown layer {name!r} in {stage!r}")
        if layers[name].stage != stage:
            raise PipelineSetupError(
                f"layer {name!r} runs in {layers[name].stage!r}, not {stage!r}"
            )
    return tuple(layers[name] for name in names)


async def _process(layer: Layer, context: Context) -> tuple[Context, Decision]:
    # Each layer gets its own copy. If it fails halfway, or keeps running in its thread
    # after a timeout, the request's context is untouched.
    own = context.model_copy(deep=True)
    result: Any
    if inspect.iscoroutinefunction(layer.process):
        result = layer.process(own)
    else:
        result = await asyncio.to_thread(layer.process, own)
    if inspect.isawaitable(result):
        result = await result
    after, decision = result
    if not isinstance(after, Context) or not isinstance(decision, Decision):
        raise TypeError("process must return (Context, Decision)")
    return after, decision


async def _finish(work: Coroutine[Any, Any, None]) -> None:
    """Run to the end even if the caller is cancelled meanwhile, then pass the cancel on."""
    task = asyncio.create_task(work)
    cancelled: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError as exc:
            cancelled = exc
    if cancelled is not None:
        raise cancelled
    task.result()


def _elapsed_ms(started: float) -> float:
    return round((perf_counter() - started) * 1000, 2)
