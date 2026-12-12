import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import eap_contracts as contracts
from eap_contracts import Context, Decision, FailMode, Message, Stage
from eap_observability import (
    AUDIT,
    AUDIT_GATE,
    NOT_RECORDED,
    AuditGateLayer,
    AuditLayer,
    ChainWriter,
    DailyFiles,
    HmacSigner,
    LocalCheckpoints,
    build_record,
    load_layers,
    verify,
)
from eap_pipeline import DirectCall, Pipeline, PipelineConfig, PipelineResult, audit_record
from eap_provider_mock import MockProvider

EXAMPLE = Path(__file__).parents[1] / "examples" / "observability.yaml"
SIGNER = HmacSigner(b"k" * 32)
# Text that must never reach the audit log. Spaces, so it can't pass as an ID or a code.
MARKER = "Marker Text 7f3a"


class Leaky:
    """A layer that tries to get text into the record every way a layer can."""

    name: str = "leaky"
    stage: Stage = "pre"
    fail_mode: FailMode = "open"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        context.metadata["leaky"] = {"note": MARKER}
        context.metadata["finops.meter"] = {"cost": MARKER, "currency": "USD", "extra": MARKER}
        context.metadata["observability.trace"] = {"trace_id": MARKER}
        context.add_finding(self.name, kind=MARKER, label=MARKER)
        return context, Decision.flag(MARKER)


class Raises:
    name: str = "raises"
    stage: Stage = "post"
    fail_mode: FailMode = "open"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        raise RuntimeError(f"failed on {MARKER}")


def chain_writer(tmp_path: Path, files: DailyFiles | None = None) -> ChainWriter:
    return ChainWriter(
        files or DailyFiles(tmp_path / "chains", "test-chain"),
        "test-chain",
        SIGNER,
        LocalCheckpoints(tmp_path / "checkpoints"),
    )


def pipeline(writer: ChainWriter, extra: list[Any] | None = None) -> Pipeline:
    layers = [AuditGateLayer(writer), *(extra or []), AuditLayer(writer)]
    stages: dict[str, list[str]] = {"pre": [], "post": [], "finally": []}
    for layer in layers:
        stages[layer.stage].append(layer.name)
    settings = PipelineConfig.model_validate({**stages, "call": "gateway"})
    return Pipeline(settings, layers, DirectCall(MockProvider()))


def context(text: str = "Hello", principal: str = "support-app") -> Context:
    return Context(
        request_id="req-1",
        tenant_id="support",
        principal=contracts.Principal(id=principal),
        messages=[Message(role="user", content=text)],
    )


def ask(pipe: Pipeline, ctx: Context | None = None) -> PipelineResult:
    return asyncio.run(pipe.run(ctx or context()))


def records(tmp_path: Path) -> list[dict[str, Any]]:
    folder = tmp_path / "chains" / "test-chain"
    return [json.loads(line) for path in sorted(folder.glob("*.jsonl")) for line in path.open()]


def test_the_layers_are_where_the_design_puts_them(tmp_path: Path) -> None:
    writer = chain_writer(tmp_path)
    gate, audit = AuditGateLayer(writer), AuditLayer(writer)
    assert isinstance(gate, contracts.Layer) and isinstance(audit, contracts.Layer)
    assert (gate.name, gate.stage, gate.fail_mode, gate.timeout_ms) == (
        AUDIT_GATE,
        "pre",
        "closed",
        50,
    )
    assert (audit.name, audit.stage, audit.fail_mode, audit.timeout_ms) == (
        AUDIT,
        "finally",
        "open",
        1000,
    )


def test_the_record_has_the_minimal_steps_fields_plus_the_trace_id() -> None:
    # Layers can't depend on the pipeline, so the record is built here; this keeps them in step.
    ctx = context()
    ctx.outcome = "allowed"
    assert set(build_record(ctx, datetime.now(UTC))) == set(audit_record(ctx)) | {"trace_id"}


def test_every_request_is_recorded_and_the_chain_verifies(tmp_path: Path) -> None:
    writer = chain_writer(tmp_path)
    pipe = pipeline(writer)
    for _ in range(3):
        assert ask(pipe).outcome == "allowed"
    writer.close()
    saved = records(tmp_path)
    assert [r["seq"] for r in saved] == [1, 2, 3]
    assert saved[0]["decisions"] == {AUDIT_GATE: "allow"}  # the audit layer can't record itself
    assert (saved[0]["tenant"], saved[0]["caller"], saved[0]["outcome"]) == (
        "support",
        "support-app",
        "allowed",
    )
    [report] = verify(tmp_path / "chains", LocalCheckpoints(tmp_path / "checkpoints"), SIGNER)
    assert report.intact and report.records == 3 and report.unprotected == 0


def test_no_text_reaches_the_record(tmp_path: Path) -> None:
    writer = chain_writer(tmp_path)
    pipe = pipeline(writer, [Leaky(), Raises()])
    ask(pipe, context(text=f"My name is {MARKER}.", principal=MARKER))
    writer.close()
    folder = tmp_path / "chains" / "test-chain"
    written = b"".join(path.read_bytes() for path in folder.glob("*.jsonl"))
    assert MARKER.encode() not in written
    [saved] = records(tmp_path)
    assert saved["caller"] == NOT_RECORDED
    assert saved["reasons"]["leaky"] == [NOT_RECORDED]
    assert saved["findings"][0]["kind"] == saved["findings"][0]["label"] == NOT_RECORDED
    assert saved["cost"]["cost"] is None and "extra" not in saved["cost"]
    assert saved["trace_id"] is None
    assert saved["reasons"]["raises"] == [contracts.LAYER_ERROR]  # the error's type, not its text


def test_a_valid_trace_id_is_copied() -> None:
    ctx = context()
    ctx.metadata["observability.trace"] = {"trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"}
    assert build_record(ctx, datetime.now(UTC))["trace_id"] == "4bf92f3577b34da6a3ce929d0e0e4736"


class FlakyFiles(DailyFiles):
    fail = False

    def append(self, day: str, line: bytes) -> None:
        if self.fail:
            raise OSError("disk full")
        super().append(day, line)


def test_the_gate_blocks_while_the_log_cant_be_written(tmp_path: Path) -> None:
    files = FlakyFiles(tmp_path / "chains", "test-chain")
    writer = chain_writer(tmp_path, files)
    pipe = pipeline(writer)

    files.fail = True
    failed = ask(pipe)
    assert failed.outcome == "allowed"  # too late to stop this reply: it was fixed before finally
    audit_step = failed.context.trace[-1]
    assert (audit_step.layer, audit_step.failed) == (AUDIT, True)

    blocked = ask(pipe)  # the next request is refused, before the model
    assert blocked.outcome == "blocked"
    assert blocked.context.trace[0].reasons == (contracts.AUDIT_UNAVAILABLE,)
    assert blocked.context.usage.attempts == 0

    files.fail = False
    recovering = ask(pipe)  # still blocked, but its record is written: that lifts the block
    assert recovering.outcome == "blocked"
    assert ask(pipe).outcome == "allowed"
    writer.close()
    assert [r["outcome"] for r in records(tmp_path)] == ["blocked", "allowed"]


def test_load_layers_shares_one_new_chain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAP_AUDIT_KEY", "k" * 32)
    gate, _, audit = load_layers(EXAMPLE, tmp_path / "chains", tmp_path / "checkpoints")
    other_gate, _, _ = load_layers(EXAMPLE, tmp_path / "chains", tmp_path / "checkpoints")
    assert gate._writer is audit._writer
    chain = gate._writer.chain
    assert chain.startswith("example-") and chain != other_gate._writer.chain


def test_load_layers_needs_the_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EAP_AUDIT_KEY", raising=False)
    with pytest.raises(ValueError, match="EAP_AUDIT_KEY"):
        load_layers(EXAMPLE, tmp_path / "chains", tmp_path / "checkpoints")


@pytest.mark.parametrize(
    "audit",
    [
        {"chain_prefix": "x", "directory": "elsewhere"},  # where the log goes is code, not config
        {"chain_prefix": "x", "checkpoint": {"key": "k" * 32}},  # the key is never in the file
        {"chain_prefix": "x", "checkpoint": {"every_records": 0}},
        {"chain_prefix": "Has Spaces"},
    ],
)
def test_bad_settings_are_errors(tmp_path: Path, audit: dict[str, Any]) -> None:
    path = tmp_path / "observability.yaml"
    path.write_text(json.dumps({"observability": {"audit": audit}}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_layers(path, tmp_path / "chains", tmp_path / "checkpoints", signer=SIGNER)
