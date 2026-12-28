"""Names used across the contracts: pipeline stages, fail modes, outcomes, standard reasons."""

from typing import Literal

Stage = Literal["pre", "post", "finally"]
"""Where a layer runs. `pre`: before the model call. `post`: after it, before the user sees
the reply. `finally`: on every path (allowed, blocked, or error). The model call itself is
the AI Gateway's job, not a layer stage."""

FailMode = Literal["open", "closed"]
"""What the pipeline does when a layer errors or times out. `closed`: block the request.
`open`: flag the request and continue."""

Outcome = Literal["allowed", "blocked", "error"]
"""How a request ended. Set by the pipeline before the `finally` stage runs."""

LAYER_ERROR = "layer_error"
"""Reason recorded when a layer raises an exception."""

LAYER_TIMEOUT = "layer_timeout"
"""Reason recorded when a layer exceeds its `timeout_ms`."""

BUDGET_EXCEEDED = "budget_exceeded"
"""Reason recorded when a tenant's budget is used up. Shared, so the HTTP service can answer
429 `insufficient_quota` without depending on the layer that enforces the budget."""

AUDIT_UNAVAILABLE = "audit_unavailable"
"""Reason recorded when requests are refused because the audit log can't be written. Shared,
so the HTTP service can answer 503 without depending on the layer that keeps the log."""

# Why the Agent / Tool Gateway refused a tool call. Shared, so an agent can report a refusal
# without depending on the gateway, and the audit log records the same names.
TOOL_NOT_ALLOWED = "tool_not_allowed"
"""The tool isn't listed for this tenant and role, or isn't known."""

ARGUMENTS_INVALID = "arguments_invalid"
"""The arguments don't match the tool's schema or one of its argument rules."""

APPROVAL_REFUSED = "approval_refused"
"""A person refused the call."""

APPROVAL_TIMEOUT = "approval_timeout"
"""Nobody approved the call in time: no answer is no."""

SERVER_CHANGED = "server_changed"
"""The MCP server's tool list no longer matches the pinned hash."""

TOOL_LIMIT = "tool_limit"
"""A limit on calls per request or per run was reached."""

TOOL_REFUSALS = frozenset(
    {
        TOOL_NOT_ALLOWED,
        ARGUMENTS_INVALID,
        APPROVAL_REFUSED,
        APPROVAL_TIMEOUT,
        SERVER_CHANGED,
        TOOL_LIMIT,
    }
)
"""Every reason the Agent / Tool Gateway refuses a call with."""
