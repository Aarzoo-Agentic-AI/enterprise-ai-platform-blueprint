"""The Tool Gateway: every tool call an agent makes goes through `call`, which runs it or
refuses it by a code.

Not a pipeline layer. The pipeline checks text going to and from the model; tool calls happen
between an agent and its tools, so the gateway sits there. `ToolCall` and `ToolResult` are
shared types in `eap_contracts` (see adr/0005).

Runs tools in this process (Day 24), with approval by a person and real values restored only
into the arguments a tool lists (Day 25), and tools from pinned MCP servers (`servers`).
"""

from __future__ import annotations

import asyncio
import copy
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from eap_contracts import (
    APPROVAL_REFUSED,
    APPROVAL_TIMEOUT,
    ARGUMENTS_INVALID,
    AUDIT_UNAVAILABLE,
    SERVER_CHANGED,
    TOOL_LIMIT,
    TOOL_NOT_ALLOWED,
    Principal,
    Scope,
    ToolCall,
    ToolResult,
    ToolSpec,
    VaultReader,
)
from eap_tool_gateway.approval import Answer, Approver, PendingCall
from eap_tool_gateway.audit import ApprovalState, AuditWriter, Decision, tool_record
from eap_tool_gateway.checks import ArgumentChecks, SchemaRefused
from eap_tool_gateway.config import ToolConfig, ToolGatewayConfig, load_config
from eap_tool_gateway.dataguard import placeholders_in, restore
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


class ServerChanged(Exception):
    """A server's tool list no longer matches its pin, so its tools don't run."""


@runtime_checkable
class ServerLink(Protocol):
    """The MCP server a tool comes from, as the gateway sees it."""

    @property
    def name(self) -> str: ...

    def current(self) -> bool:
        """True while the server's tool list is the one pinned in the config."""
        ...


@dataclass(frozen=True)
class Tool:
    """A tool: what the model is told about it, and the code that runs it.

    A tool in this process has no `server`: its schema and description are part of the code,
    reviewed with it. A tool from an MCP server links to it, and its schema and description
    are the ones the server's pin covers. The config adds the risk class, the argument rules,
    and the timeout; a tool needs both to be loaded.
    """

    spec: ToolSpec
    run: ToolFunction
    server: ServerLink | None = None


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
        session_id: str | None = None,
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


@dataclass
class _Notes:
    """What a call's record says beyond its outcome, filled in as the checks go."""

    approval: ApprovalState | None = None
    approval_id: str | None = None
    approver: str | None = None
    restored: int = 0
    kept: int = 0


class AllowlistToolGateway:
    """Allows only the tools listed for the caller's tenant and roles, checks their
    arguments, keeps to the limits, and writes an audit record for every call."""

    def __init__(
        self,
        config: ToolGatewayConfig,
        tools: Iterable[Tool],
        audit: AuditWriter,
        *,
        vault: VaultReader | None = None,
        approver: Approver | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`vault` gives real values for the arguments tools list; without one, tools get
        placeholders. `approver` asks a person; without one, calls that need a person are
        refused."""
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
        for name, code in given.items():
            server = name.partition(".")[0]
            if server in config.servers and (code.server is None or code.server.name != server):
                raise ValueError(f"a tool takes the name of an MCP server it isn't from: {name}")
            if code.server is not None and server not in config.servers:
                raise ValueError(f"a tool from an MCP server that isn't configured: {name}")
        for name, tool in config.tools.items():
            properties = given[name].spec.input_schema.get("properties", {})
            for argument in tool.personal_data:
                if argument not in properties:
                    raise SchemaRefused(
                        f"personal_data names an argument the schema doesn't have: {argument}"
                    )
        self.config = config
        self._entries = {
            name: _Entry(
                given[name], tool, ArgumentChecks(given[name].spec.input_schema, tool.rules)
            )
            for name, tool in config.tools.items()
        }
        self._limits = CallLimits(config.limits)
        self._audit = audit
        self._vault = vault
        self._approver = approver
        self._now = now

    def allowed(self, tenant_id: str, principal: Principal) -> tuple[ToolSpec, ...]:
        """The tools this caller may call, to put in `Context.tools`: the model is told about
        no others, and not about the tools of a server that changed."""
        return tuple(
            self._entries[name].tool.spec
            for name in sorted(self._names(tenant_id, principal))
            if _current(self._entries[name].tool)
        )

    async def call(
        self,
        tenant_id: str,
        principal: Principal,
        request_id: str,
        call: ToolCall,
        *,
        run_id: str | None = None,
        session_id: str | None = None,
    ) -> ToolResult:
        """`run_id` names the agent's run, for its limits; `session_id` names the session whose
        values may be restored. Both come from the agent's runtime, never from the model."""
        start = time.perf_counter()
        run = run_id if run_id is not None else request_id
        entry = self._entries.get(call.name)
        notes = _Notes(kept=placeholders_in(call.arguments))
        if not self._audit.healthy():
            outcome = _refused(call, AUDIT_UNAVAILABLE)
        else:
            try:
                outcome = await self._decide(
                    tenant_id, principal, request_id, run, session_id, call, entry, notes
                )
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
            approval=notes.approval,
            approval_id=notes.approval_id,
            approver=notes.approver,
            placeholders_restored=notes.restored,
            placeholders_kept=notes.kept,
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
        session_id: str | None,
        call: ToolCall,
        entry: _Entry | None,
        notes: _Notes,
    ) -> _Outcome:
        if not self._limits.admit(run_id, request_id, call.name, call.arguments):
            return _refused(call, TOOL_LIMIT)
        # Unknown and not allowed get the same refusal, so the agent can't probe what exists.
        if entry is None or call.name not in self._names(tenant_id, principal):
            return _refused(call, TOOL_NOT_ALLOWED)
        # Before any value is restored or anyone is asked: a changed server gets neither.
        if not _current(entry.tool):
            return _refused(call, SERVER_CHANGED)
        arguments = dict(call.arguments)
        listed = entry.config.personal_data
        if listed and self._vault is not None and session_id:
            scope = Scope(tenant_id, "session", principal.id, session_id)
            restored = restore(call, listed, await self._vault.load(scope))
            arguments, notes.restored, notes.kept = (
                restored.arguments,
                restored.restored,
                restored.kept,
            )
        # Checked as the tool will receive them, so a `hosts` rule sees the real address.
        rule = entry.checks.failure(arguments)
        if rule is not None:
            return _refused(call, ARGUMENTS_INVALID, rule)
        if entry.config.risk in self.config.approval.required_for:
            refusal = await self._approve(
                tenant_id, principal, request_id, run_id, call, entry, arguments, notes
            )
            if refusal is not None:
                return refusal
        return await self._run(call, entry, arguments)

    async def _approve(
        self,
        tenant_id: str,
        principal: Principal,
        request_id: str,
        run_id: str,
        call: ToolCall,
        entry: _Entry,
        arguments: dict[str, Any],
        notes: _Notes,
    ) -> _Outcome | None:
        """None if a person approved this exact call; else the refusal."""
        if self._approver is None:
            notes.approval = "unavailable"
            return _refused(call, APPROVAL_REFUSED)
        risk = entry.config.risk
        pending = PendingCall(
            approval_id=uuid.uuid4().hex,
            tenant_id=tenant_id,
            requester=principal.id,
            request_id=request_id,
            run_id=run_id,
            tool=call.name,
            server=call.name.partition(".")[0],
            risk=risk,
            second_person=risk in self.config.approval.second_person_for,
            _shown=dict(call.arguments),
            _received=arguments,
        )
        notes.approval_id = pending.approval_id
        try:
            answer = await asyncio.wait_for(
                self._approver.ask(pending), timeout=self.config.approval.timeout_s
            )
        except TimeoutError:
            notes.approval = "timeout"
            return _refused(call, APPROVAL_TIMEOUT)
        except Exception as error:
            notes.approval = "unavailable"
            return _refused(call, APPROVAL_REFUSED, error=type(error).__name__)
        if not isinstance(answer, Answer) or answer.approval_id != pending.approval_id:
            notes.approval = "refused"  # an answer for another call is no answer for this one
            return _refused(call, APPROVAL_REFUSED)
        notes.approver = answer.approver_id
        if not answer.approved or (pending.second_person and answer.approver_id == principal.id):
            notes.approval = "refused"
            return _refused(call, APPROVAL_REFUSED)
        notes.approval = "approved"
        return None

    async def _run(self, call: ToolCall, entry: _Entry, arguments: dict[str, Any]) -> _Outcome:
        try:
            content = await asyncio.wait_for(
                entry.tool.run(copy.deepcopy(arguments)), timeout=entry.config.timeout_ms / 1000
            )
        except TimeoutError:
            return _refused(call, TOOL_TIMEOUT)
        except ServerChanged:  # the server changed while the call waited
            return _refused(call, SERVER_CHANGED)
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


def _current(tool: Tool) -> bool:
    return tool.server is None or tool.server.current()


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
    *,
    vault: VaultReader | None = None,
    approver: Approver | None = None,
) -> AllowlistToolGateway:
    """The gateway from a config file (or a parsed config), with the tools and the audit
    writer, the vault, and the approver passed in code: a config change can't add code to run,
    send the records somewhere else, or change who approves."""
    parsed = config if isinstance(config, ToolGatewayConfig) else load_config(config)
    return AllowlistToolGateway(parsed, tools, audit, vault=vault, approver=approver)
