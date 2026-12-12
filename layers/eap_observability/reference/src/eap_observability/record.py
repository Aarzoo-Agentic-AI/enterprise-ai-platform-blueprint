"""The audit record: a fixed list of fields copied from the context, each checked for its form.

It holds IDs, codes, counts, and timings. It never reads messages, the response, or exception
text, and it copies a value written by a layer only if it has the form of a code, so no text
can reach the audit log this way. The fields are those of the pipeline's minimal audit step,
plus `trace_id`; the chain writer adds `chain`, `seq`, `prev`, and `hash`.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from eap_contracts import Context

NOT_RECORDED = "not_recorded"
"""Stands in for a value that doesn't have the form it must have."""

# The forms values must have. Anything else is replaced, never copied.
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}")
CODE = re.compile(r"[a-z0-9][a-z0-9_.:-]{0,63}")
LABEL = re.compile(r"[A-Za-z0-9_.:-]{0,64}")
TRACE_ID = re.compile(r"[0-9a-f]{32}")

TRACE_KEY = "observability.trace"
"""Where `observability.trace` puts the request's trace ID in the metadata."""

# FinOps' cost fields, as the minimal audit step checks them.
_COST_FIELDS: dict[str, re.Pattern[str]] = {
    "cost": re.compile(r"[0-9]{1,20}(?:\.[0-9]{1,30})?"),
    "currency": re.compile(r"[A-Z]{3}"),
    "route": ID,
    "month": re.compile(r"[0-9]{4}-[0-9]{2}"),
}


def build_record(context: Context, now: datetime) -> dict[str, Any]:
    """The record for one request, before the chain writer adds its fields."""
    run = context.metadata.get("pipeline", {})
    run = run if isinstance(run, dict) else {}
    usage = context.usage
    return {
        "time": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "request_id": checked(context.request_id, ID),
        "trace_id": _trace_id(context.metadata.get(TRACE_KEY)),
        "tenant": checked(context.tenant_id, ID),
        "caller": checked(context.principal.id, ID) if context.principal else None,
        "outcome": context.outcome,
        "error": checked(run.get("error"), CODE, missing=None),
        "stream_complete": _bool(run.get("stream_complete")),
        "decisions": {checked(step.layer, CODE): step.action.value for step in context.trace},
        "reasons": {
            checked(step.layer, CODE): [checked(reason, CODE) for reason in step.reasons]
            for step in context.trace
            if step.reasons
        },
        "findings": [
            {
                "layer": checked(finding.layer, CODE),
                "kind": checked(finding.kind, CODE),
                "label": checked(finding.label, LABEL),
                "count": finding.count,
                "score": finding.score,
            }
            for finding in context.findings
        ],
        "model": {
            "provider": checked(usage.provider, ID, missing=None),
            "name": checked(usage.model, ID, missing=None),
            "attempts": usage.attempts,
            "finish_reason": context.finish_reason,
        },
        "tokens": {"input": usage.input_tokens, "output": usage.output_tokens},
        "cost": cost_record(context.metadata.get("finops.meter")),
        "latency_ms": {
            "total": number(run.get("total_ms")),
            "model": number(run.get("model_ms")),
        },
    }


def checked(value: Any, form: re.Pattern[str], missing: str | None = NOT_RECORDED) -> str | None:
    """The value if it is a string of this form; `missing` if it is None; else NOT_RECORDED."""
    if value is None:
        return missing
    return value if isinstance(value, str) and form.fullmatch(value) else NOT_RECORDED


def _trace_id(trace: Any) -> str | None:
    value = trace.get("trace_id") if isinstance(trace, dict) else None
    return value if isinstance(value, str) and TRACE_ID.fullmatch(value) else None


def _bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return round(float(value), 2)


def cost_record(meter: Any) -> dict[str, Any] | None:
    """Cost, currency, whether the model had a price, route, and month; None if not metered."""
    if not isinstance(meter, dict):
        return None
    record: dict[str, Any] = {
        name: value if isinstance(value, str) and form.fullmatch(value) else None
        for name, form in _COST_FIELDS.items()
        for value in [meter.get(name)]
    }
    record["priced"] = meter.get("priced") is True
    return record
