"""OpenTelemetry for the trace layer: `uv sync --extra otel`.

`OtelSpans` hands each finished span to an OpenTelemetry span processor; use a batching one,
so the request never waits on the network:

    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    spans = OtelSpans(BatchSpanProcessor(OTLPSpanExporter()))  # endpoint from OTEL_* variables

`OtelMetrics` records the metrics with an OpenTelemetry meter. Only the attributes and labels
the trace layer builds are sent; this module adds none.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from importlib.metadata import version

from opentelemetry.metrics import Counter, Histogram, Meter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor
from opentelemetry.sdk.util.instrumentation import InstrumentationScope
from opentelemetry.trace import SpanContext, SpanKind, Status, StatusCode, TraceFlags

from eap_observability.trace import SpanRecord

SCOPE = InstrumentationScope("eap_observability", version("eap-observability"))
_KINDS = {"server": SpanKind.SERVER, "internal": SpanKind.INTERNAL, "client": SpanKind.CLIENT}
# Units as the OpenTelemetry conventions write them.
_UNITS = {
    "eap.requests": "{request}",
    "eap.request.duration": "ms",
    "eap.layer.decisions": "{decision}",
    "eap.layer.duration": "ms",
    "eap.tokens": "{token}",
    "eap.cost": "",  # the currency is a label
    "eap.audit.failures": "{failure}",
}


class OtelSpans:
    """A `SpanExporter` for the trace layer that passes spans to an OpenTelemetry processor."""

    def __init__(self, processor: SpanProcessor, resource: Resource | None = None) -> None:
        self._processor = processor
        self._resource = resource if resource is not None else Resource.create({})

    def export(self, spans: Sequence[SpanRecord]) -> None:
        for span in spans:
            self._processor.on_end(self._readable(span))

    def _readable(self, span: SpanRecord) -> ReadableSpan:
        parent = None if span.parent_id is None else _context(span.trace_id, span.parent_id)
        return ReadableSpan(
            name=span.name,
            context=_context(span.trace_id, span.span_id),
            parent=parent,
            resource=self._resource,
            attributes=dict(span.attributes),
            kind=_KINDS[span.kind],
            status=Status(StatusCode.ERROR) if span.error else Status(StatusCode.UNSET),
            start_time=span.start_ns,
            end_time=span.end_ns,
            instrumentation_scope=SCOPE,
        )


class OtelMetrics:
    """`Metrics` for the trace and audit layers, recorded with an OpenTelemetry meter."""

    def __init__(self, meter: Meter) -> None:
        self._meter = meter
        self._counters: dict[str, Counter] = {}
        self._histograms: dict[str, Histogram] = {}
        self._lock = threading.Lock()  # the audit layer runs in a thread

    def add(self, name: str, value: float, labels: Mapping[str, str]) -> None:
        with self._lock:
            if name not in self._counters:
                unit = _UNITS.get(name, "")
                self._counters[name] = self._meter.create_counter(name, unit=unit)
            counter = self._counters[name]
        counter.add(value, dict(labels))

    def record(self, name: str, value: float, labels: Mapping[str, str]) -> None:
        with self._lock:
            if name not in self._histograms:
                unit = _UNITS.get(name, "")
                self._histograms[name] = self._meter.create_histogram(name, unit=unit)
            histogram = self._histograms[name]
        histogram.record(value, dict(labels))


def _context(trace_id: str, span_id: str) -> SpanContext:
    return SpanContext(
        int(trace_id, 16),
        int(span_id, 16),
        is_remote=False,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
    )
