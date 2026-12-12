import asyncio
import importlib.util
from typing import Any

import pytest

from eap_contracts import Context, Decision, FailMode, Message, Stage
from eap_observability import TraceLayer
from eap_pipeline import DirectCall, Pipeline, PipelineConfig
from eap_provider_mock import MockProvider

INSTALL = "uv sync --all-packages --extra otel"
installed = importlib.util.find_spec("opentelemetry.sdk") is not None
pytestmark = pytest.mark.skipif(not installed, reason=f"needs the otel extra: {INSTALL}")
MARKER = "Marker Text 7f3a"


class Leaky:
    name: str = "leaky"
    stage: Stage = "pre"
    fail_mode: FailMode = "open"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        context.metadata["finops.meter"] = {"cost": "0.5", "currency": MARKER}
        return context, Decision.flag(MARKER)


def run(layer: TraceLayer, extra: list[Any] | None = None, text: str = "Hello") -> None:
    layers = [*(extra or []), layer]
    stages: dict[str, list[str]] = {"pre": [], "post": [], "finally": []}
    for each in layers:
        stages[each.stage].append(each.name)
    settings = PipelineConfig.model_validate({**stages, "call": "gateway"})
    pipeline = Pipeline(settings, layers, DirectCall(MockProvider()))
    context = Context(
        request_id="req-1", tenant_id="support", messages=[Message(role="user", content=text)]
    )
    asyncio.run(pipeline.run(context))


def otel() -> tuple[TraceLayer, Any, Any]:
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from eap_observability.otel import OtelMetrics, OtelSpans

    exporter, reader = InMemorySpanExporter(), InMemoryMetricReader()
    meter = MeterProvider(metric_readers=[reader]).get_meter("test")
    layer = TraceLayer(OtelSpans(SimpleSpanProcessor(exporter)), OtelMetrics(meter))
    return layer, exporter, reader


def test_spans_reach_opentelemetry_with_their_ids_kinds_and_times() -> None:
    from opentelemetry.trace import SpanKind, StatusCode

    layer, exporter, _ = otel()
    run(layer)
    root, model = exporter.get_finished_spans()
    assert (root.name, root.kind, root.parent) == ("request", SpanKind.SERVER, None)
    assert model.name == "chat mock-1" and model.kind == SpanKind.CLIENT
    assert model.parent.span_id == root.context.span_id
    assert model.context.trace_id == root.context.trace_id
    assert model.attributes["gen_ai.provider.name"] == "mock"
    assert root.status.status_code == StatusCode.UNSET
    assert root.start_time <= model.start_time <= model.end_time <= root.end_time


def test_metrics_reach_opentelemetry() -> None:
    layer, _, reader = otel()
    run(layer)
    run(layer)
    data = reader.get_metrics_data()
    points = {
        metric.name: metric
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
    }
    requests = points["eap.requests"]
    [point] = requests.data.data_points
    assert point.value == 2 and dict(point.attributes) == {
        "tenant": "support",
        "outcome": "allowed",
    }
    assert requests.unit == "{request}" and points["eap.request.duration"].unit == "ms"


def test_no_text_reaches_what_opentelemetry_exports() -> None:
    layer, exporter, reader = otel()
    run(layer, [Leaky()], text=f"My name is {MARKER}.")
    exported = "".join(span.to_json() for span in exporter.get_finished_spans())
    exported += reader.get_metrics_data().to_json()
    assert MARKER not in exported and "My name" not in exported
