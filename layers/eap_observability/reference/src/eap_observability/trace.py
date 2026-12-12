"""Traces and metrics, built after the request from what the pipeline recorded.

Every attribute and label comes from a fixed list, and every value a layer or provider wrote
is checked for its form first, as in the audit record. Nothing here reads messages, the
response, or exception text, so no text can reach a trace backend this way.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from eap_contracts import Context, Decision, FailMode, LayerResult, Stage
from eap_observability.record import CODE, ID, TRACE_KEY, checked, cost_record, number

TRACE = "observability.trace"

Value = str | bool | int | float | tuple[str, ...]
Kind = Literal["server", "internal", "client"]

# The OpenTelemetry GenAI conventions are at Development status, so their names may change.
# They are set here only. Checked against the conventions on 2026-12-11.
GENAI_OPERATION = "chat"


@dataclass(frozen=True)
class SpanRecord:
    """One finished span, in the form any exporter can turn into its own."""

    name: str
    trace_id: str  # 32 hex digits
    span_id: str  # 16 hex digits
    parent_id: str | None
    start_ns: int  # Unix time in nanoseconds
    end_ns: int
    kind: Kind = "internal"
    error: bool = False
    attributes: Mapping[str, Value] = field(default_factory=dict)


@runtime_checkable
class SpanExporter(Protocol):
    def export(self, spans: Sequence[SpanRecord]) -> None:
        """Take the finished spans of one request. Must not wait on the network."""
        ...


@runtime_checkable
class Metrics(Protocol):
    def add(self, name: str, value: float, labels: Mapping[str, str]) -> None:
        """Add to a counter."""
        ...

    def record(self, name: str, value: float, labels: Mapping[str, str]) -> None:
        """Record one value of a histogram."""
        ...


class InMemorySpans:
    """Keeps the most recent spans, for the demo and tests. The default."""

    def __init__(self, limit: int = 10_000) -> None:
        self._spans: deque[SpanRecord] = deque(maxlen=limit)
        self._lock = threading.Lock()

    def export(self, spans: Sequence[SpanRecord]) -> None:
        with self._lock:
            self._spans.extend(spans)

    def spans(self, trace_id: str | None = None) -> list[SpanRecord]:
        with self._lock:
            return [span for span in self._spans if trace_id in (None, span.trace_id)]


Series = tuple[str, tuple[tuple[str, str], ...]]  # the metric's name and its labels, sorted


class InMemoryMetrics:
    """Counters and histograms in memory, for the demo and tests. The default."""

    def __init__(self) -> None:
        self.counters: dict[Series, float] = {}
        self.histograms: dict[Series, list[float]] = {}
        self._lock = threading.Lock()

    def add(self, name: str, value: float, labels: Mapping[str, str]) -> None:
        with self._lock:
            key = _series(name, labels)
            self.counters[key] = self.counters.get(key, 0.0) + value

    def record(self, name: str, value: float, labels: Mapping[str, str]) -> None:
        with self._lock:
            self.histograms.setdefault(_series(name, labels), []).append(value)

    def total(self, name: str, **labels: str) -> float:
        """The sum of a counter over every series whose labels include these."""
        with self._lock:
            return sum(
                value
                for (metric, series), value in self.counters.items()
                if metric == name and labels.items() <= dict(series).items()
            )


def _series(name: str, labels: Mapping[str, str]) -> Series:
    return name, tuple(sorted(labels.items()))


class TraceLayer:
    """Put it in `finally`, after `finops.meter` and before `observability.audit`.

    It turns the request's trace into spans and metrics, and puts the trace ID in the
    metadata, so the audit record can be joined with the spans. It sees the layers that ran
    before it, not itself or the ones after it.
    """

    name: str = TRACE
    stage: Stage = "finally"
    # Open: losing a trace must never cost a user their reply.
    fail_mode: FailMode = "open"
    timeout_ms: int = 100

    def __init__(self, spans: SpanExporter | None = None, metrics: Metrics | None = None) -> None:
        self.spans = spans if spans is not None else InMemorySpans()
        self.metrics = metrics if metrics is not None else InMemoryMetrics()

    async def process(self, context: Context) -> tuple[Context, Decision]:
        trace_id = secrets.token_hex(16)  # random, never derived from the request
        self.spans.export(build_spans(context, trace_id, time.time_ns()))
        record_metrics(self.metrics, context)
        context.metadata[TRACE_KEY] = {"trace_id": trace_id}
        return context, Decision.allow()


def build_spans(context: Context, trace_id: str, now_ns: int) -> list[SpanRecord]:
    """One span for the request, one per layer, and one for the model call.

    Durations are those the pipeline measured. Start times are worked out: the layers of a
    stage run one after another, so each span starts where the one before it ended. For a
    streamed reply, `post` layers really ran while the model was streaming; their spans are
    placed after the model's.
    """
    run = _run(context)
    steps = context.trace
    total = _ns(number(run.get("total_ms")) or 0.0)
    after_total = sum(_ns(step.latency_ms) for step in steps if step.stage == "finally")
    start = now_ns - total - after_total
    root = secrets.token_hex(8)
    spans: list[SpanRecord] = []
    cursor = start

    def add(name: str, duration: int, attributes: dict[str, Value], **extra: Any) -> None:
        nonlocal cursor
        span_id = secrets.token_hex(8)
        spans.append(
            SpanRecord(
                name,
                trace_id,
                span_id,
                root,
                cursor,
                cursor + duration,
                **extra,
                attributes=attributes,
            )
        )
        cursor += duration

    model_ms = number(run.get("model_ms"))
    model_placed = model_ms is None  # None: the model wasn't called
    for step in steps:
        if not model_placed and step.stage != "pre":
            add(*_model(context, run, model_ms or 0.0), kind="client", error=_model_failed(run))
            model_placed = True
        add(f"{step.stage} {checked(step.layer, CODE)}", _ns(step.latency_ms), _layer(step))
    if not model_placed:
        add(*_model(context, run, model_ms or 0.0), kind="client", error=_model_failed(run))
    end = max(cursor, start + total + after_total)
    request = SpanRecord(
        "request",
        trace_id,
        root,
        None,
        start,
        end,
        "server",
        context.outcome == "error",
        _request(context, run),
    )
    return [request, *spans]


def _request(context: Context, run: dict[str, Any]) -> dict[str, Value]:
    attributes: dict[str, Value] = {
        "eap.request_id": checked(context.request_id, ID) or "",
        "eap.tenant": checked(context.tenant_id, ID) or "",
        "eap.outcome": context.outcome or "",
    }
    if isinstance(run.get("stream_complete"), bool):
        attributes["eap.stream_complete"] = run["stream_complete"]
    if run.get("error") is not None:
        attributes["eap.error"] = checked(run.get("error"), CODE) or ""
    return attributes


def _layer(step: LayerResult) -> dict[str, Value]:
    return {
        "eap.layer": checked(step.layer, CODE) or "",
        "eap.stage": step.stage,
        "eap.action": step.action.value,
        "eap.reasons": tuple(checked(reason, CODE) or "" for reason in step.reasons),
        "eap.failed": step.failed,
    }


def _model(
    context: Context, run: dict[str, Any], model_ms: float
) -> tuple[str, int, dict[str, Value]]:
    """The model call's span, with the GenAI conventions' attribute names."""
    usage = context.usage
    model = checked(usage.model, ID, missing=None)
    attributes: dict[str, Value] = {
        "gen_ai.operation.name": GENAI_OPERATION,
        "gen_ai.provider.name": checked(usage.provider, ID, missing=None) or "unknown",
        "gen_ai.usage.input_tokens": usage.input_tokens,
        "gen_ai.usage.output_tokens": usage.output_tokens,
        "eap.attempts": usage.attempts,
    }
    if model is not None:
        attributes["gen_ai.request.model"] = model
        attributes["gen_ai.response.model"] = model
    if context.finish_reason is not None:
        attributes["gen_ai.response.finish_reasons"] = (context.finish_reason,)
    if _model_failed(run):
        attributes["error.type"] = str(run["error"])
    name = f"{GENAI_OPERATION} {model}" if model else GENAI_OPERATION
    return name, _ns(model_ms), attributes


def _model_failed(run: dict[str, Any]) -> bool:
    return run.get("error") in ("model_error", "model_timeout")


def record_metrics(metrics: Metrics, context: Context) -> None:
    """The request's counts and timings, with a fixed set of labels."""
    run = _run(context)
    tenant = checked(context.tenant_id, ID) or ""
    outcome = context.outcome or ""
    metrics.add("eap.requests", 1, {"tenant": tenant, "outcome": outcome})
    total = number(run.get("total_ms"))
    if total is not None:
        metrics.record("eap.request.duration", total, {"outcome": outcome})
    for step in context.trace:
        layer = checked(step.layer, CODE) or ""
        # One count per decision; a decision with several reasons is counted under its first.
        reason = (checked(step.reasons[0], CODE) or "") if step.reasons else "none"
        metrics.add(
            "eap.layer.decisions",
            1,
            {"layer": layer, "action": step.action.value, "reason": reason},
        )
        metrics.record("eap.layer.duration", step.latency_ms, {"layer": layer})
    usage = context.usage
    for direction, tokens in (("input", usage.input_tokens), ("output", usage.output_tokens)):
        if tokens:
            metrics.add("eap.tokens", tokens, {"tenant": tenant, "direction": direction})
    cost = cost_record(context.metadata.get("finops.meter"))
    if cost and cost["cost"] is not None and cost["currency"] is not None:
        metrics.add(
            "eap.cost", float(cost["cost"]), {"tenant": tenant, "currency": cost["currency"]}
        )


def _run(context: Context) -> dict[str, Any]:
    run = context.metadata.get("pipeline", {})
    return run if isinstance(run, dict) else {}


def _ns(ms: float) -> int:
    return round(ms * 1_000_000)
