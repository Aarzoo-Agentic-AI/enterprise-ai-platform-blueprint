"""One audit record per tool call: IDs, codes, and a duration, each checked for its form.

It never holds the arguments, the result, a hash of either, or an error's text. The gateway
doesn't import Observability: it writes to any `AuditWriter`, and Observability's
`ChainWriter` is one, so tool calls and requests can share one chain.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal, Protocol

NOT_RECORDED = "not_recorded"

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}")
CODE = re.compile(r"[a-z0-9][a-z0-9_.:-]{0,63}")
RULE = re.compile(r"[A-Za-z0-9_-]{1,64}\.[A-Za-z0-9_]{1,64}")
ERROR_TYPE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")

Decision = Literal["allowed", "refused"]
ApprovalState = Literal["approved", "refused", "timeout", "unavailable"]
"""What became of a call that waited for a person; `unavailable` means no one could be asked."""


class AuditWriter(Protocol):
    def append(self, record: dict[str, Any]) -> dict[str, Any]: ...

    def healthy(self) -> bool: ...


def checked(value: Any, form: re.Pattern[str]) -> str | None:
    """The value if it is a string of this form; None if it is None; else `not_recorded`."""
    if value is None:
        return None
    return value if isinstance(value, str) and form.fullmatch(value) else NOT_RECORDED


def tool_record(
    *,
    now: datetime,
    request_id: str,
    run_id: str,
    tenant_id: str,
    caller: str,
    call_id: str,
    tool: str,
    risk: str | None,
    decision: Decision,
    reason: str | None,
    rule: str | None = None,
    error: str | None = None,
    truncated: bool = False,
    approval: ApprovalState | None = None,
    approval_id: str | None = None,
    approver: str | None = None,
    placeholders_restored: int = 0,
    placeholders_kept: int = 0,
    duration_ms: float,
) -> dict[str, Any]:
    server, _, _ = tool.partition(".")
    return {
        "time": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "kind": "tool_call",
        "request_id": checked(request_id, ID),
        "run_id": checked(run_id, ID),
        "tenant": checked(tenant_id, ID),
        "caller": checked(caller, ID),
        "call_id": checked(call_id, ID),
        "server": checked(server, ID),
        "tool": checked(tool, ID),
        "risk": checked(risk, CODE),
        "decision": decision,
        "reason": checked(reason, CODE),
        "rule": checked(rule, RULE),
        "error": checked(error, ERROR_TYPE),
        "truncated": truncated,
        "approval": approval,
        "approval_id": checked(approval_id, ID),
        "approver": checked(approver, ID),
        "placeholders": {"restored": placeholders_restored, "kept": placeholders_kept},
        "duration_ms": round(duration_ms, 2),
    }
