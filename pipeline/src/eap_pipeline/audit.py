"""The minimal audit step: one JSON line per request, with no raw content."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eap_contracts import Context, Decision, FailMode, Stage


class AuditLog:
    """Put it last in `finally`: it records only the layers that ran before it.

    It copies a fixed list of fields and never reads messages, the response, or other
    layers' metadata. The Observability & Audit layer replaces it later.
    """

    name: str = "audit"
    stage: Stage = "finally"
    fail_mode: FailMode = "open"
    timeout_ms: int = 1000

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()

    def process(self, context: Context) -> tuple[Context, Decision]:
        line = json.dumps(audit_record(context))
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8", newline="\n") as file:
                file.write(line + "\n")
        return context, Decision.allow()


def audit_record(context: Context) -> dict[str, Any]:
    run = context.metadata.get("pipeline", {})
    usage = context.usage
    trace = context.trace
    return {
        "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "request_id": context.request_id,
        "tenant": context.tenant_id,
        "outcome": context.outcome,
        "error": run.get("error"),
        "stream_complete": run.get("stream_complete"),
        "decisions": {result.layer: result.action.value for result in trace},
        "reasons": {result.layer: list(result.reasons) for result in trace if result.reasons},
        "findings": [finding.model_dump(exclude_none=True) for finding in context.findings],
        "model": {
            "provider": usage.provider,
            "name": usage.model,
            "attempts": usage.attempts,
            "finish_reason": context.finish_reason,
        },
        "tokens": {"input": usage.input_tokens, "output": usage.output_tokens},
        "latency_ms": {"total": run.get("total_ms"), "model": run.get("model_ms")},
    }
