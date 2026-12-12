import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

import eap_contracts as contracts
from eap_contracts import Context, Decision, FailMode, Message, Stage
from eap_observability import (
    AUDIT,
    TRACE,
    AuditGateLayer,
    AuditLayer,
    ChainWriter,
    DailyFiles,
    HmacSigner,
    InMemoryMetrics,
    InMemorySpans,
    LocalCheckpoints,
    SpanRecord,
    TraceLayer,
    load_layers,
)
from eap_pipeline import DirectCall, Pipeline, PipelineConfig, PipelineResult
from eap_provider_mock import MockProvider, Scenario

EXAMPLE = Path(__file__).parents[1] / "examples" / "observability.yaml"
SIGNER = HmacSigner(b"k" * 32)
# Text that must never reach a span or a metric. Spaces, so it can't pass as an ID or a code.
MARKER = "Marker Text 7f3a"
TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"


class Check:
    def __init__(self, name: str, stage: Stage, block: bool = False) -> None:
        self.name, self.stage, self.block = name, stage, block

    fail_mode: FailMode = "open"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        return context, Decision.block("prompt_injection") if self.block else Decision.allow()


class Priced:
    """Stands in for FinOps' meter: writes the cost block the metrics read."""

    name: str = "finops.meter"
    stage: Stage = "finally"
    fail_mode: FailMode = "open"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        context.metadata["finops.meter"] = {"cost": "0.0012", "currency": "USD", "priced": True}
        return context, Decision.allow()


class Leaky:
    """A layer that tries to get text into spans and metrics every way a layer can."""

    name: str = "leaky"
    stage: Stage = "pre"
    fail_mode: FailMode = "open"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        context.metadata["leaky"] = {"note": MARKER}
        context.metadata["finops.meter"] = {"cost": MARKER, "currency": MARKER}
        context.add_finding(self.name, kind=MARKER, label=MARKER)
        return context, Decision.flag(MARKER)


class Raises:
    name: str = "raises"
    stage: Stage = "post"
    fail_mode: FailMode = "open"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        raise RuntimeError(f"failed on {MARKER}")


class Observed:
    """A pipeline with the trace and audit layers, and what they wrote."""

    def __init__(
        self,
        tmp_path: Path,
        extra: list[Any] | None = None,
        scenario: Scenario = "normal",
        files: DailyFiles | None = None,
    ) -> None:
        self.writer = ChainWriter(
            files or DailyFiles(tmp_path / "chains", "test-chain"),
            "test-chain",
            SIGNER,
            LocalCheckpoints(tmp_path / "checkpoints"),
        )
        self.spans, self.metrics = InMemorySpans(), InMemoryMetrics()
        self.trace = TraceLayer(self.spans, self.metrics)
        layers = [
            AuditGateLayer(self.writer),
            *(extra or []),
            self.trace,
            AuditLayer(self.writer, self.metrics),
        ]
        stages: dict[str, list[str]] = {"pre": [], "post": [], "finally": []}
        for layer in layers:
            stages[layer.stage].append(layer.name)
        settings = PipelineConfig.model_validate({**stages, "call": "gateway"})
        self.pipeline = Pipeline(settings, layers, DirectCall(MockProvider(scenario)))

    def ask(self, text: str = "Hello", stream: bool = False) -> PipelineResult:
        return asyncio.run(self._ask(context(text), stream))

    async def _ask(self, ctx: Context, stream: bool) -> PipelineResult:
        if not stream:
            return await self.pipeline.run(ctx)
        async with self.pipeline.stream(ctx) as reply:
            async for _ in reply:
                pass
        return reply.result

    def records(self, tmp_path: Path) -> list[dict[str, Any]]:
        folder = tmp_path / "chains" / "test-chain"
        return [json.loads(line) for path in sorted(folder.glob("*.jsonl")) for line in path.open()]


def context(text: str = "Hello") -> Context:
    return Context(
        request_id="req-1",
        tenant_id="support",
        principal=contracts.Principal(id="support-app"),
        messages=[Message(role="user", content=text)],
    )


def by_name(spans: list[SpanRecord]) -> dict[str, SpanRecord]:
    return {span.name: span for span in spans}


def test_the_layer_is_where_the_design_puts_it() -> None:
    layer = TraceLayer()
    assert isinstance(layer, contracts.Layer)
    assert (layer.name, layer.stage, layer.fail_mode, layer.timeout_ms) == (
        TRACE,
        "finally",
        "open",
        100,
    )


def test_an_allowed_request_has_a_span_per_layer_and_one_for_the_model(tmp_path: Path) -> None:
    observed = Observed(tmp_path, [Check("guard.in", "pre"), Check("guard.out", "post")])
    observed.ask()
    spans = observed.spans.spans()
    assert [span.name for span in spans] == [
        "request",
        "pre observability.audit_gate",
        "pre guard.in",
        "chat mock-1",
        "post guard.out",
    ]  # the trace layer sees the layers before it, not itself or the audit layer
    root, *children = spans
    assert root.parent_id is None and root.kind == "server" and not root.error
    assert {span.parent_id for span in children} == {root.span_id}
    assert len({span.trace_id for span in spans}) == 1 and len(root.trace_id) == 32
    assert root.attributes == {
        "eap.request_id": "req-1",
        "eap.tenant": "support",
        "eap.outcome": "allowed",
    }
    # Durations are measured; starts are worked out, one span after the other.
    for before, after in zip(children, children[1:], strict=False):
        assert after.start_ns == before.end_ns
    assert root.start_ns == children[0].start_ns and root.end_ns >= children[-1].end_ns
    assert by_name(spans)["pre guard.in"].attributes == {
        "eap.layer": "guard.in",
        "eap.stage": "pre",
        "eap.action": "allow",
        "eap.reasons": (),
        "eap.failed": False,
    }


def test_the_model_span_uses_the_genai_conventions(tmp_path: Path) -> None:
    observed = Observed(tmp_path)
    result = observed.ask()
    model = by_name(observed.spans.spans())["chat mock-1"]
    assert model.kind == "client" and not model.error
    assert model.attributes == {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": "mock",
        "gen_ai.request.model": "mock-1",
        "gen_ai.response.model": "mock-1",
        "gen_ai.usage.input_tokens": result.context.usage.input_tokens,
        "gen_ai.usage.output_tokens": result.context.usage.output_tokens,
        "gen_ai.response.finish_reasons": ("stop",),
        "eap.attempts": 0,
    }
    # Content is never set, by name or by value.
    assert not any(".messages" in key or "instructions" in key for key in model.attributes)


def test_a_request_blocked_before_the_model_has_no_model_span(tmp_path: Path) -> None:
    observed = Observed(tmp_path, [Check("guard.in", "pre", block=True)])
    observed.ask()
    spans = by_name(observed.spans.spans())
    assert "chat mock-1" not in spans and "chat" not in spans
    assert spans["pre guard.in"].attributes["eap.reasons"] == ("prompt_injection",)
    assert spans["request"].attributes["eap.outcome"] == "blocked"


def test_a_failed_model_call_is_an_error_span(tmp_path: Path) -> None:
    observed = Observed(tmp_path, scenario="error")
    observed.ask()
    spans = observed.spans.spans()
    root, model = spans[0], spans[-1]
    assert root.error and root.attributes["eap.error"] == "model_error"
    assert model.name == "chat" and model.error and model.attributes["error.type"] == "model_error"


def test_a_streamed_reply_places_post_layers_after_the_model(tmp_path: Path) -> None:
    observed = Observed(tmp_path, [Check("guard.out", "post")])
    observed.ask(stream=True)
    spans = observed.spans.spans()
    assert [span.name for span in spans][-2:] == ["chat mock-1", "post guard.out"]
    assert spans[0].attributes["eap.stream_complete"] is True


def test_the_audit_record_carries_the_trace_id(tmp_path: Path) -> None:
    observed = Observed(tmp_path)
    observed.ask()
    observed.ask()
    observed.writer.close()
    roots = [span for span in observed.spans.spans() if span.parent_id is None]
    saved = observed.records(tmp_path)
    assert [record["trace_id"] for record in saved] == [root.trace_id for root in roots]
    assert roots[0].trace_id != roots[1].trace_id  # random per request
    assert saved[0]["decisions"][TRACE] == "allow"


def test_metrics_count_requests_decisions_tokens_and_cost(tmp_path: Path) -> None:
    observed = Observed(tmp_path, [Check("guard.in", "pre"), Priced()])
    result = observed.ask()
    observed.ask()
    metrics = observed.metrics
    assert metrics.total("eap.requests", tenant="support", outcome="allowed") == 2
    assert metrics.total("eap.layer.decisions", layer="guard.in", action="allow") == 2
    assert metrics.total("eap.layer.decisions", reason="none") == 6  # gate, guard.in, meter
    tokens = result.context.usage.input_tokens
    assert metrics.total("eap.tokens", direction="input") == 2 * tokens
    assert metrics.total("eap.cost", tenant="support", currency="USD") == pytest.approx(0.0024)
    assert len(metrics.histograms[("eap.request.duration", (("outcome", "allowed"),))]) == 2
    labels = {name for _, series in metrics.counters for name, _ in series}
    assert labels == {"tenant", "outcome", "layer", "action", "reason", "direction", "currency"}


def test_failed_audit_writes_are_counted(tmp_path: Path) -> None:
    class Failing(DailyFiles):
        def append(self, day: str, line: bytes) -> None:
            raise OSError("disk full")

    observed = Observed(tmp_path, files=Failing(tmp_path / "chains", "test-chain"))
    result = observed.ask()
    assert (result.context.trace[-1].layer, result.context.trace[-1].failed) == (AUDIT, True)
    observed.ask()  # blocked by the gate; its write fails too
    assert observed.metrics.total("eap.audit.failures", kind="write") == 2
    assert observed.metrics.total("eap.audit.failures", kind="checkpoint") == 0


def test_no_text_reaches_spans_or_metrics(tmp_path: Path) -> None:
    observed = Observed(tmp_path, [Leaky(), Raises()])
    observed.ask(f"My name is {MARKER}.")
    shown = repr(observed.spans.spans()) + repr(observed.metrics.counters)
    shown += repr(observed.metrics.histograms)
    assert MARKER not in shown and "failed on" not in shown
    spans = by_name(observed.spans.spans())
    assert spans["pre leaky"].attributes["eap.reasons"] == ("not_recorded",)
    assert spans["post raises"].attributes["eap.reasons"] == (contracts.LAYER_ERROR,)
    assert observed.metrics.total("eap.cost") == 0  # the cost wasn't a number: not counted


def test_load_layers_gives_three_layers_sharing_one_chain_and_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EAP_AUDIT_KEY", "k" * 32)
    layers = load_layers(EXAMPLE, tmp_path / "chains", tmp_path / "checkpoints")
    assert (layers.gate.name, layers.trace.name, layers.audit.name) == (
        "observability.audit_gate",
        TRACE,
        AUDIT,
    )
    assert layers.gate._writer is layers.audit.writer
    assert layers.audit._metrics is layers.trace.metrics
    assert isinstance(layers.trace.spans, InMemorySpans)


def test_the_trace_id_is_kept_in_the_metadata() -> None:
    ctx = context()
    ctx.outcome = "allowed"
    done, decision = asyncio.run(TraceLayer().process(ctx))
    assert decision.action == contracts.Action.ALLOW
    assert len(done.metadata["observability.trace"]["trace_id"]) == len(TRACE_ID)
