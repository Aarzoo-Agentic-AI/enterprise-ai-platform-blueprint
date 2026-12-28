"""The state of one request, and the result the caller gets."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Literal

from eap_contracts import Context, Outcome, ProviderError, ToolCall, Usage

RunError = Literal["model_error", "model_timeout", "model_refused", "no_response", "cancelled"]


@dataclass(frozen=True)
class PipelineResult:
    outcome: Outcome
    status: int
    reply: str
    """The only text the client may see. On a block or error it is the configured message."""
    context: Context
    """Internal: can hold the model's blocked reply or restored personal data."""
    error: RunError | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    """The tool calls the model asked for, once every check has passed; none on a block or an
    error. The agent sends each one to the Tool Gateway, never straight to a tool."""


@dataclass
class Run:
    """The state of one request while it is in the pipeline."""

    context: Context
    started: float = field(default_factory=perf_counter)
    model_ms: float | None = None
    stream_complete: bool | None = None
    """Streaming only: False if the model's reply was cut short, so token counts may be low."""
    outcome: Outcome | None = None
    reply: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    error: RunError | None = None

    @classmethod
    def start(cls, context: Context, *, stream: bool) -> Run:
        # Work on a copy with the pipeline-owned fields cleared, so callers can reuse a context.
        return cls(
            context.model_copy(
                deep=True,
                update={
                    "response": None,
                    "stream": stream,
                    "usage": Usage(),
                    "finish_reason": None,
                    "findings": [],
                    "trace": [],
                    "outcome": None,
                },
            )
        )

    def allow(self) -> None:
        """Every check has passed. Fixes the reply, so a `finally` layer can't change it."""
        if self.context.response is None:
            self.outcome, self.error = "error", "no_response"
        else:
            self.outcome, self.reply = "allowed", self.context.response.content
            self.tool_calls = self.context.response.tool_calls


def call_failed(error: Exception, *, timed_out: bool) -> tuple[Outcome, RunError]:
    """How a failed model call ends the request. A refusal is a block by the model's own
    rules, not an outage: the client gets the block message, and no alert counts it."""
    if timed_out:
        return "error", "model_timeout"
    if isinstance(error, ProviderError) and error.kind == "refused":
        return "blocked", "model_refused"
    return "error", "model_error"


async def finish(work: Coroutine[Any, Any, None]) -> None:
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


def elapsed_ms(started: float) -> float:
    return round((perf_counter() - started) * 1000, 2)
