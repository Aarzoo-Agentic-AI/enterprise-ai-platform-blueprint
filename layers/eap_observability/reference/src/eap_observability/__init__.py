"""Observability & Audit: traces and metrics, a tamper-evident audit log, and a gate for it."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from eap_observability.audit import AUDIT, AUDIT_GATE, AuditGateLayer, AuditLayer
from eap_observability.chain import ZERO, AuditSink, ChainWriter, DailyFiles, record_hash
from eap_observability.checkpoints import (
    Checkpoint,
    CheckpointStore,
    HmacSigner,
    LocalCheckpoints,
    Signer,
    canonical,
)
from eap_observability.config import ObservabilityConfig, load_config
from eap_observability.record import NOT_RECORDED, build_record
from eap_observability.trace import (
    TRACE,
    InMemoryMetrics,
    InMemorySpans,
    Metrics,
    SpanExporter,
    SpanRecord,
    TraceLayer,
    build_spans,
    record_metrics,
)
from eap_observability.verify import ChainReport, Problem, verify


class Layers(NamedTuple):
    """The three layers: `gate` first in `pre`; `trace`, then `audit` last, in `finally`."""

    gate: AuditGateLayer
    trace: TraceLayer
    audit: AuditLayer


def new_chain_name(prefix: str) -> str:
    """The prefix, the start time in UTC, and a random part, so two copies never share one."""
    return f"{prefix}-{datetime.now(UTC):%Y%m%dt%H%M%Sz}-{secrets.token_hex(3)}"


def load_layers(
    path: str | Path,
    directory: str | Path,
    checkpoints: str | Path | CheckpointStore,
    signer: Signer | None = None,
    spans: SpanExporter | None = None,
    metrics: Metrics | None = None,
) -> Layers:
    """The three layers from one file; the gate and the audit layer share one new chain.

    `directory` holds the chains and `checkpoints` the signed heads (a folder, as a stand-in,
    or a store). Both are passed in code, never named in the file. Without a `signer`, the
    key comes from the environment variable the file names; a missing key is an error.
    `spans` and `metrics` default to memory; `eap_observability.otel` has OpenTelemetry's.
    """
    config = load_config(path).audit
    settings = config.checkpoint
    signer = signer if signer is not None else HmacSigner.from_env(settings.key_env)
    store = (
        checkpoints if isinstance(checkpoints, CheckpointStore) else LocalCheckpoints(checkpoints)
    )
    chain = new_chain_name(config.chain_prefix)
    writer = ChainWriter(
        DailyFiles(directory, chain),
        chain,
        signer,
        store,
        every_records=settings.every_records,
        every_seconds=settings.every_seconds,
    )
    trace = TraceLayer(spans, metrics)
    return Layers(AuditGateLayer(writer), trace, AuditLayer(writer, trace.metrics))


__all__ = [
    "AUDIT",
    "AUDIT_GATE",
    "NOT_RECORDED",
    "ZERO",
    "AuditGateLayer",
    "AuditLayer",
    "AuditSink",
    "ChainReport",
    "ChainWriter",
    "Checkpoint",
    "CheckpointStore",
    "DailyFiles",
    "HmacSigner",
    "InMemoryMetrics",
    "InMemorySpans",
    "Layers",
    "LocalCheckpoints",
    "Metrics",
    "ObservabilityConfig",
    "Problem",
    "Signer",
    "SpanExporter",
    "SpanRecord",
    "TRACE",
    "TraceLayer",
    "build_record",
    "build_spans",
    "canonical",
    "load_config",
    "load_layers",
    "new_chain_name",
    "record_hash",
    "record_metrics",
    "verify",
]
