"""The Tool Gateway: every tool call an agent makes goes through `call`, which runs it or
refuses it by a code.

Not a pipeline layer. The pipeline checks text going to and from the model; tool calls happen
between an agent and its tools, so the gateway sits there. `ToolCall` and `ToolResult` are
shared types in `eap_contracts` (see adr/0005).

Part 1 (Day 24) runs tools in this process. Approval, placeholders in arguments, MCP servers,
and sandboxes come on Day 25; until then, tools whose risk class needs approval aren't loaded.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from eap_contracts import (
    ARGUMENTS_INVALID,
    AUDIT_UNAVAILABLE,
    TOOL_LIMIT,
    TOOL_NOT_ALLOWED,
    Principal,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from eap_tool_gateway.audit import AuditWriter, Decision, tool_record
from eap_tool_gateway.checks import ArgumentChecks
from eap_tool_gateway.config import ToolConfig, ToolGatewayConfig, load_config
from eap_tool_gateway.limits import CallLimits

logger = logging.getLogger(__name__)

TOOL_TIMEOUT = "tool_timeout"
"""The tool didn't finish within its `timeout_ms`."""
TOOL_ERROR = "tool_error"
"""The tool raised, or returned something other than text. Its error's type is in the audit
record; its text is never kept, because it can repeat the arguments."""
CHECK_FAILED = "check_failed"
"""A check itself failed. The call doesn't run: what can't be checked isn't allowed."""

ToolFunction = Callable[[dict[str, Any]], Awaitable[str]]


@dataclass(frozen=True)
class Tool:
    """A tool in this process: what the model is told about it, and the code that runs it.

    The schema and description are part of the code, reviewed with it. The config adds the
    risk class, the argument rules, and the timeout; a tool needs both to be loaded.
    """

    spec: ToolSpec
    run: ToolFunction


@runtime_checkable
class ToolGateway(Protocol):
    async def call(
        self,
        tenant_id: str,
        principal: Principal,
        request_id: str,
        call: ToolCall,
        *,
        run_id: str | None = None,
    ) -> ToolResult: ...


@dataclass(frozen=True)
class _Entry:
    tool: Tool
    config: ToolConfig
    checks: ArgumentChecks


@dataclass
class _Outcome:
    result: ToolResult
    decision: Decision
    reason: str | None = None
    rule: str | None = None
    error: str | None = None
    truncated: bool = False


class AllowlistToolGateway:
    """Allows only the tools listed for the caller's tenant and roles, checks their
    arguments, keeps to the limits, and writes an audit record for every call."""

    def __init__(
        self,
        config: ToolGatewayConfig,
        tools: Iterable[Tool],
        audit: AuditWriter,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        listed = list(tools)
        given = {tool.spec.name: tool for tool in listed}
        if len(given) != len(listed):
            raise ValueError("two tools have the same name")
        missing = sorted(set(config.tools) - set(given))
        unconfigured = sorted(set(given) - set(config.tools))
        if missing:
            raise ValueError(f"tools in the config with no code: {', '.join(missing)}")
        if unconfigured:
            raise ValueError(f"tools with no config, so no risk class: {', '.join(unconfigured)}")
        waiting = sorted(
            name for name, tool in config.tools.items() if tool.risk in config.approval.required_for
        )
        if waiting:
            # Approval comes on Day 25. Until then a tool that needs it isn't loaded at all.
            raise ValueError(f"tools that need approval, not supported yet: {', '.join(waiting)}")
        self.config = config
        self._entries = {
            name: _Entry(
                given[name], tool, ArgumentChecks(given[name].spec.input_schema, tool.rules)
            )
            for name, tool in config.tools.items()
        }
        self._limits = CallLimits(config.limits)
        self._audit = audit
        self._now = now

    def allowed(self, tenant_id: str, principal: Principal) -> tuple[ToolSpec, ...]:
        """The tools this caller may call, to put in `Context.tools`: the model is told about
        no others."""
        return tuple(
            self._entries[name].tool.spec for name in sorted(self._names(tenant_id, principal))
        )

    async def call(
        self,
        tenant_id: str,
        principal: Principal,
        request_id: str,
        call: ToolCall,
        *,
        run_id: str | None = None,
    ) -> ToolResult:
        start = time.perf_counter()
        run = run_id if run_id is not None else request_id
        entry = self._entries.get(call.name)
        if not self._audit.healthy():
            outcome = _refused(call, AUDIT_UNAVAILABLE)
        else:
            try:
                outcome = await self._decide(tenant_id, principal, request_id, run, call, entry)
            except Exception as error:  # a check failed, not the tool: fail closed
                logger.warning("tool gateway check failed (%s)", type(error).__name__)
                outcome = _refused(call, CHECK_FAILED)
        known = entry is not None and call.name in self._names(tenant_id, principal)
        record = tool_record(
            now=self._now(),
            request_id=request_id,
            run_id=run,
            tenant_id=tenant_id,
            caller=principal.id,
            call_id=call.id,
            # The tool's name is recorded only if the caller may call it, so a record never
            # holds a name the model made up, which can be any text that fits the form.
            tool=call.name if known else "unknown.unknown",
            risk=entry.config.risk if entry is not None and known else None,
            decision=outcome.decision,
            reason=outcome.reason,
            rule=outcome.rule,
            error=outcome.error,
            truncated=outcome.truncated,
            duration_ms=(time.perf_counter() - start) * 1000,
        )
        try:
            self._audit.append(record)
        except Exception as error:
            # The writer now reports itself unhealthy, so later calls are refused until a
            # write succeeds. This call has already run, so its result is still returned: a
            # record written before the call runs is planned for v0.4.
            logger.warning("tool call audit record failed (%s)", type(error).__name__)
        return outcome.result

    async def _decide(
        self,
        tenant_id: str,
        principal: Principal,
        request_id: str,
        run_id: str,
        call: ToolCall,
        entry: _Entry | None,
    ) -> _Outcome:
        if not self._limits.admit(run_id, request_id, call.name, call.arguments):
            return _refused(call, TOOL_LIMIT)
        # Unknown and not allowed get the same refusal, so the agent can't probe what exists.
        if entry is None or call.name not in self._names(tenant_id, principal):
            return _refused(call, TOOL_NOT_ALLOWED)
        rule = entry.checks.failure(call.arguments)
        if rule is not None:
            return _refused(call, ARGUMENTS_INVALID, rule)
        return await self._run(call, entry)

    async def _run(self, call: ToolCall, entry: _Entry) -> _Outcome:
        try:
            content = await asyncio.wait_for(
                entry.tool.run(dict(call.arguments)), timeout=entry.config.timeout_ms / 1000
            )
        except TimeoutError:
            return _refused(call, TOOL_TIMEOUT)
        except Exception as error:
            return _refused(call, TOOL_ERROR, error=type(error).__name__)
        if not isinstance(content, str):
            return _refused(call, TOOL_ERROR, error="TypeError")
        limit = self.config.limits.result_max_chars
        truncated = len(content) > limit
        result = ToolResult(tool_call_id=call.id, content=content[:limit])
        return _Outcome(result, "allowed", truncated=truncated)

    def _names(self, tenant_id: str, principal: Principal) -> set[str]:
        roles = self.config.allow.get(tenant_id, {})
        return {name for role in principal.roles for name in roles.get(role, ())}


def _refused(
    call: ToolCall, reason: str, rule: str | None = None, error: str | None = None
) -> _Outcome:
    # The model sees the code and the rule's name, never a value: it can try again, and the
    # limits stop it from trying forever.
    content = f"refused: {reason}" + (f" ({rule})" if rule else "")
    return _Outcome(
        ToolResult(tool_call_id=call.id, content=content, refused=reason),
        "refused",
        reason,
        rule,
        error,
    )


def load_tool_gateway(
    config: ToolGatewayConfig | str | Path,
    tools: Iterable[Tool],
    audit: AuditWriter,
) -> AllowlistToolGateway:
    """The gateway from a config file (or a parsed config), with the tools and the audit
    writer passed in code: a config change can't add code to run or send the records
    somewhere else."""
    parsed = config if isinstance(config, ToolGatewayConfig) else load_config(config)
    return AllowlistToolGateway(parsed, tools, audit)
