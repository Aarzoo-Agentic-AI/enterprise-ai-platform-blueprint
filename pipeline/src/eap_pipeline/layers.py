"""Runs one layer: applies its timeout and fail mode, and records the result."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Iterable
from time import perf_counter
from typing import Any

from eap_contracts import (
    LAYER_ERROR,
    LAYER_TIMEOUT,
    Action,
    Context,
    Decision,
    Layer,
    LayerResult,
)
from eap_pipeline.state import Run, elapsed_ms

logger = logging.getLogger("eap_pipeline")


async def blocked(run: Run, layers: Iterable[Layer]) -> bool:
    """Run the layers in order. Stops at the first block."""
    for layer in layers:
        if (await run_layer(run, layer)).blocks:
            return True
    return False


async def run_layer(run: Run, layer: Layer) -> Decision:
    started = perf_counter()
    failed = False
    timer = asyncio.timeout(layer.timeout_ms / 1000)
    try:
        async with timer:
            after, decision = await _process(layer, run.context)
        run.context = adopt(run.context, after)
    except Exception as exc:
        failed = True
        decision = failure(layer, exc, timed_out=timer.expired())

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
            latency_ms=elapsed_ms(started),
            failed=failed,
        )
    )
    return decision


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


def adopt(before: Context, after: Context) -> Context:
    """Take over a layer's changes, except to the fields that belong to the pipeline."""
    return after.model_copy(
        update={
            "request_id": before.request_id,
            "tenant_id": before.tenant_id,
            "trace": before.trace,
            "outcome": before.outcome,
        }
    )


def failure(layer: Layer, exc: Exception, *, timed_out: bool) -> Decision:
    """The decision for a layer that raised or timed out, from its fail mode."""
    reason = LAYER_TIMEOUT if timed_out else LAYER_ERROR
    # The exception text may contain prompt content, so only its type is logged.
    logger.warning("%s: %s (%s)", layer.name, reason, type(exc).__name__)
    return Decision.block(reason) if layer.fail_mode == "closed" else Decision.flag(reason)
