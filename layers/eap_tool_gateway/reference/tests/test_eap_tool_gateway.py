"""The Tool Gateway, part 1: registry, allowlist, argument checks, limits, runner, audit.

Every refusal is tested, and that it fails closed: a call that can't be checked or recorded
doesn't run. A marker string stands in for personal data; it must never reach a record.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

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
from eap_tool_gateway import (
    CHECK_FAILED,
    TOOL_ERROR,
    TOOL_TIMEOUT,
    AllowlistToolGateway,
    SchemaRefused,
    Tool,
    ToolGateway,
    ToolGatewayConfig,
    load_config,
    load_tool_gateway,
)

EXAMPLE = Path(__file__).parents[1] / "examples" / "tool_gateway.yaml"
MARKER = "MARKER-7f3a-person@example.org"
AGENT = Principal(id="agent-1", roles=("helpdesk-agent",))
SUPERVISOR = Principal(id="sup-1", roles=("supervisor",))


class Records:
    """An audit writer like Observability's `ChainWriter`: unhealthy after a failed write."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.fail = False
        self._ok = True

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        if self.fail:
            self._ok = False
            raise OSError(f"disk full at /var/audit/{MARKER}")
        self._ok = True
        self.records.append(record)
        return record

    def healthy(self) -> bool:
        return self._ok


class Ran:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def tool(self, name: str, properties: dict[str, Any], reply: str = "ok") -> Tool:
        async def run(arguments: dict[str, Any]) -> str:
            self.calls.append((name, arguments))
            return reply

        schema = {"type": "object", "properties": properties}
        return Tool(
            ToolSpec(name=name, description=f"{name} (synthetic)", input_schema=schema), run
        )


def example_tools(ran: Ran) -> list[Tool]:
    return [
        ran.tool(
            "tickets.search",
            {"query": {"type": "string"}, "status": {"type": "string"}},
            reply="T-1: printer offline",
        ),
        ran.tool(
            "tickets.create",
            {
                "title": {"type": "string"},
                "priority": {"type": "integer"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "owner": {"type": "object", "properties": {"team": {"type": "string"}}},
            },
        ),
        ran.tool("kb.read", {"path": {"type": "string"}}),
        ran.tool("status.check", {"url": {"type": "string"}}),
    ]


def make(**limits: Any) -> tuple[AllowlistToolGateway, Ran, Records]:
    config = load_config(EXAMPLE)
    if limits:
        config = config.model_copy(update={"limits": config.limits.model_copy(update=limits)})
    ran, records = Ran(), Records()
    return load_tool_gateway(config, example_tools(ran), records), ran, records


def call(
    gateway: AllowlistToolGateway,
    name: str,
    arguments: dict[str, Any] | None = None,
    *,
    principal: Principal = AGENT,
    tenant: str = "tenant-a",
    request: str = "req-1",
    run: str | None = None,
    call_id: str = "call-1",
) -> ToolResult:
    tool_call = ToolCall(id=call_id, name=name, arguments=arguments or {})
    return asyncio.run(gateway.call(tenant, principal, request, tool_call, run_id=run))


# --- loading -------------------------------------------------------------------------------


def test_the_example_config_loads() -> None:
    gateway, _, _ = make()
    assert isinstance(gateway, ToolGateway)


def config_with(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "tools": {"tickets.search": {"risk": "read"}},
        "allow": {"tenant-a": {"helpdesk-agent": ["tickets.search"]}},
    }
    data.update(changes)
    return data


@pytest.mark.parametrize(
    "data",
    [
        config_with(limits={"calls_per_requst": 5}),  # a typo is an error, not a default
        config_with(tools={"tickets.search": {"risk": "harmless"}}),
        config_with(tools={"search": {"risk": "read"}}),  # not server.tool
        config_with(tools={"tickets.search": {}}),  # no risk class
        config_with(allow={"tenant-a": {"helpdesk-agent": ["tickets.delete"]}}),
        config_with(tools={"tickets.search": {"risk": "read", "rules": {"query": {}}}}),
        config_with(
            tools={"tickets.search": {"risk": "read", "rules": {"n": {"min": 5, "max": 1}}}}
        ),
        config_with(
            tools={"tickets.search": {"risk": "read", "rules": {"q": {"pattern": "(unclosed"}}}}
        ),
        config_with(
            tools={"kb.read": {"risk": "read", "rules": {"path": {"paths": ["relative/"]}}}}
        ),
        config_with(
            tools={"web.get": {"risk": "read", "rules": {"url": {"hosts": ["Example.com"]}}}}
        ),
    ],
)
def test_bad_configs_are_refused(data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ToolGatewayConfig.model_validate(data)


def single(tool: Tool, risk: str = "read", rules: dict[str, Any] | None = None) -> None:
    config = ToolGatewayConfig.model_validate(
        {"tools": {tool.spec.name: {"risk": risk, "rules": rules or {}}}}
    )
    AllowlistToolGateway(config, [tool], Records())


def test_every_configured_tool_needs_code_and_every_tool_needs_a_config() -> None:
    ran = Ran()
    config = load_config(EXAMPLE)
    with pytest.raises(ValueError, match="no code: kb.read"):
        load_tool_gateway(
            config, [t for t in example_tools(ran) if t.spec.name != "kb.read"], Records()
        )
    extra = ran.tool("mail.send", {"to": {"type": "string"}})
    with pytest.raises(ValueError, match="no config, so no risk class: mail.send"):
        load_tool_gateway(config, [*example_tools(ran), extra], Records())
    with pytest.raises(ValueError, match="same name"):
        load_tool_gateway(config, [*example_tools(ran), example_tools(ran)[0]], Records())


@pytest.mark.parametrize("risk", ["send", "irreversible"])
def test_tools_that_need_approval_are_not_loaded_yet(risk: str) -> None:
    with pytest.raises(ValueError, match="need approval"):
        single(Ran().tool("mail.send", {"to": {"type": "string"}}), risk)


def test_a_class_taken_off_the_approval_list_loads() -> None:
    tool = Ran().tool("mail.send", {"to": {"type": "string"}})
    config = ToolGatewayConfig.model_validate(
        {"approval": {"required_for": ["irreversible"]}, "tools": {"mail.send": {"risk": "send"}}}
    )
    AllowlistToolGateway(config, [tool], Records())


@pytest.mark.parametrize(
    ("properties_or_schema", "message"),
    [
        ({"type": "object", "additionalProperties": True}, "additionalProperties"),
        (
            {"type": "object", "properties": {"o": {"type": "object", "additionalProperties": {}}}},
            "additionalProperties",
        ),
        ({"type": "object", "unevaluatedProperties": True}, "unevaluatedProperties"),
        (
            {"type": "object", "properties": {"a": {"$ref": "https://example.com/s.json"}}},
            "own parts",
        ),
        ({"type": "object", "allOf": [{"$ref": "other.json#/x"}]}, "own parts"),
        ({"type": "object", "properties": {"a": {"type": "strng"}}}, "not a valid JSON Schema"),
    ],
)
def test_schemas_that_allow_extra_properties_or_fetch_references_are_refused(
    properties_or_schema: dict[str, Any], message: str
) -> None:
    async def run(arguments: dict[str, Any]) -> str:
        return "ok"

    tool = Tool(ToolSpec(name="tickets.search", input_schema=properties_or_schema), run)
    with pytest.raises(SchemaRefused, match=message):
        single(tool)


def test_a_rule_must_name_an_argument_the_schema_has() -> None:
    with pytest.raises(SchemaRefused, match="query"):
        single(Ran().tool("tickets.search", {"q": {"type": "string"}}), rules={"query": {"max": 1}})


# --- the allowlist ---------------------------------------------------------------------------


def test_an_allowed_call_runs_and_is_recorded() -> None:
    gateway, ran, records = make()
    result = call(gateway, "tickets.search", {"query": "printer"})
    assert result == ToolResult(tool_call_id="call-1", content="T-1: printer offline")
    assert ran.calls == [("tickets.search", {"query": "printer"})]
    [record] = records.records
    assert {k: record[k] for k in ("kind", "tool", "server", "risk", "decision", "reason")} == {
        "kind": "tool_call",
        "tool": "tickets.search",
        "server": "tickets",
        "risk": "read",
        "decision": "allowed",
        "reason": None,
    }
    assert record["request_id"] == record["run_id"] == "req-1"
    assert (record["tenant"], record["caller"], record["call_id"]) == (
        "tenant-a",
        "agent-1",
        "call-1",
    )


@pytest.mark.parametrize(
    ("name", "principal", "tenant"),
    [
        ("tickets.search", AGENT, "tenant-b"),  # another tenant
        ("status.check", AGENT, "tenant-a"),  # another role's tool
        ("tickets.search", Principal(id="agent-2", roles=("intern",)), "tenant-a"),
        ("tickets.search", Principal(id="agent-3"), "tenant-a"),  # no roles
        ("tickets.delete", AGENT, "tenant-a"),  # a tool that doesn't exist
        ("delete_everything", AGENT, "tenant-a"),  # not even server.tool
    ],
)
def test_unknown_and_forbidden_tools_get_the_same_refusal(
    name: str, principal: Principal, tenant: str
) -> None:
    gateway, ran, records = make()
    result = call(
        gateway, name, {"url": "https://status.example.com/"}, principal=principal, tenant=tenant
    )
    assert result == ToolResult(
        tool_call_id="call-1", content="refused: tool_not_allowed", refused=TOOL_NOT_ALLOWED
    )
    assert ran.calls == []
    [record] = records.records
    assert (record["decision"], record["reason"]) == ("refused", TOOL_NOT_ALLOWED)
    # A record never holds a name the caller may not call: it could be any text the model wrote.
    assert (record["tool"], record["server"], record["risk"]) == (
        "unknown.unknown",
        "unknown",
        None,
    )


def test_roles_add_up_and_the_model_is_told_only_about_allowed_tools() -> None:
    gateway, _, _ = make()
    names = [spec.name for spec in gateway.allowed("tenant-a", AGENT)]
    assert names == ["kb.read", "tickets.create", "tickets.search"]
    both = Principal(id="p", roles=("helpdesk-agent", "supervisor"))
    assert [s.name for s in gateway.allowed("tenant-a", both)][-1] == "tickets.search"
    assert "status.check" in {s.name for s in gateway.allowed("tenant-a", both)}
    assert gateway.allowed("tenant-b", SUPERVISOR) == ()


# --- argument checks -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "arguments", "rule"),
    [
        ("tickets.search", {"query": "x", "admin": True}, "schema.additionalProperties"),
        (
            "tickets.create",
            {"owner": {"team": "it", "extra": MARKER}},
            "schema.additionalProperties",
        ),
        ("tickets.create", {"priority": "high"}, "schema.type"),
        ("tickets.create", {"tags": ["ok", 3]}, "schema.type"),
        ("tickets.search", {"status": "deleted"}, "status.pattern"),
        ("tickets.search", {"status": "open "}, "status.pattern"),  # the whole string must match
        ("tickets.create", {"priority": 0}, "priority.min"),
        ("tickets.create", {"priority": 5}, "priority.max"),
        ("tickets.create", {"priority": True}, "schema.type"),  # a bool isn't a number
        ("kb.read", {"path": "/kb/public/../private/salaries"}, "path.paths"),
        ("kb.read", {"path": "/kb/publicity/x"}, "path.paths"),  # a sibling, not inside
        ("kb.read", {"path": "kb/public/x"}, "path.paths"),  # relative
        ("kb.read", {"path": "//kb/public/x"}, "path.paths"),
        ("kb.read", {"path": "/kb/public/..\\..\\x"}, "path.paths"),
    ],
)
def test_arguments_that_fail_a_check_are_refused_by_the_check_s_name(
    name: str, arguments: dict[str, Any], rule: str
) -> None:
    gateway, ran, records = make()
    result = call(gateway, name, arguments)
    assert result.refused == ARGUMENTS_INVALID
    assert result.content == f"refused: arguments_invalid ({rule})"
    assert records.records[0]["rule"] == rule
    assert ran.calls == []


def test_a_required_argument_must_be_there() -> None:
    async def run(arguments: dict[str, Any]) -> str:
        return "ok"

    schema = {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}
    config = ToolGatewayConfig.model_validate(
        {"tools": {"tickets.get": {"risk": "read"}}, "allow": {"t": {"r": ["tickets.get"]}}}
    )
    gateway = AllowlistToolGateway(
        config, [Tool(ToolSpec(name="tickets.get", input_schema=schema), run)], Records()
    )
    result = call(gateway, "tickets.get", {}, principal=Principal(id="p", roles=("r",)), tenant="t")
    assert result.content == "refused: arguments_invalid (schema.required)"


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://status.example.com/api/health", True),
        ("http://STATUS.example.com:8443/x", True),
        ("https://status.example.com./", True),
        ("https://status.example.com@evil.example/", False),  # a user part
        ("https://evil.example/?u=https://status.example.com", False),
        ("https://evil.example\\@status.example.com/", False),  # a backslash
        ("https://ops@status.example.com/", False),  # any user part, even before the right host
        ("https://status.example.com/\\evil", False),  # a backslash anywhere
        ("https://sub.status.example.com/", False),  # hosts match exactly
        ("ftp://status.example.com/", False),
        ("https://status.example.com:port/", False),
        ("https://status.example.com /", False),
        ("ops@status.example.com", True),  # an email address
        ("ops@evil.example", False),
        ("ops@status.example.com, a@evil.example", False),  # two addresses in one
        ("a@b@status.example.com", False),
        (["https://status.example.com/", "https://evil.example/"], False),  # each item checked
    ],
)
def test_hosts_are_checked_exactly(url: Any, allowed: bool) -> None:
    async def run(arguments: dict[str, Any]) -> str:
        return "ok"

    schema = {"type": "object", "properties": {"url": {}}}
    config = ToolGatewayConfig.model_validate(
        {
            "tools": {
                "status.check": {
                    "risk": "read",
                    "rules": {"url": {"hosts": ["status.example.com"]}},
                }
            },
            "allow": {"t": {"r": ["status.check"]}},
        }
    )
    gateway = AllowlistToolGateway(
        config, [Tool(ToolSpec(name="status.check", input_schema=schema), run)], Records()
    )
    result = call(
        gateway, "status.check", {"url": url}, principal=Principal(id="p", roles=("r",)), tenant="t"
    )
    assert (result.refused is None) == allowed


def test_a_path_inside_the_prefix_passes() -> None:
    gateway, ran, _ = make()
    assert call(gateway, "kb.read", {"path": "/kb/public/printers/../vpn.md"}).refused is None
    assert ran.calls == [("kb.read", {"path": "/kb/public/printers/../vpn.md"})]


def test_refusals_never_repeat_the_value() -> None:
    gateway, _, records = make()
    for arguments in ({"query": MARKER, "extra": MARKER}, {"status": MARKER}):
        result = call(gateway, "tickets.search", arguments)
        assert MARKER not in result.content
    assert MARKER not in json.dumps(records.records)


# --- limits ----------------------------------------------------------------------------------


def test_calls_per_request() -> None:
    gateway, ran, _ = make(calls_per_request=2)
    results = [call(gateway, "tickets.search", {"query": str(i)}, run=f"run-{i}") for i in range(3)]
    assert [r.refused for r in results] == [None, None, TOOL_LIMIT]
    assert call(gateway, "tickets.search", {"query": "x"}, request="req-2").refused is None
    assert len(ran.calls) == 3


def test_calls_per_run_across_requests_and_the_run_stays_stopped() -> None:
    gateway, _, _ = make(calls_per_run=3)
    results = [
        call(gateway, "tickets.search", {"query": str(i)}, request=f"req-{i}", run="run-1")
        for i in range(5)
    ]
    assert [r.refused for r in results] == [None, None, None, TOOL_LIMIT, TOOL_LIMIT]
    assert (
        call(gateway, "tickets.search", {"query": "x"}, request="req-9", run="run-2").refused
        is None
    )


def test_the_same_call_repeated_stops_the_run() -> None:
    gateway, ran, _ = make()
    same = [
        call(gateway, "tickets.search", {"query": "x"}, request=f"req-{i}", run="r")
        for i in range(3)
    ]
    assert [r.refused for r in same] == [None, None, TOOL_LIMIT]
    # Stopped: a different call in the same run is refused too.
    assert (
        call(gateway, "tickets.search", {"query": "y"}, request="req-5", run="r").refused
        == TOOL_LIMIT
    )
    assert len(ran.calls) == 2


def test_a_different_call_in_between_resets_the_repeat_count() -> None:
    gateway, _, _ = make()
    queries = ["x", "x", "y", "x", "x"]
    results = [
        call(gateway, "tickets.search", {"query": q}, request=f"q{i}", run="r")
        for i, q in enumerate(queries)
    ]
    assert all(r.refused is None for r in results)


def test_refused_calls_count_too() -> None:
    gateway, _, _ = make(calls_per_run=2)
    call(gateway, "tickets.delete", request="a", run="r")
    call(gateway, "tickets.search", {"admin": 1}, request="b", run="r")
    assert (
        call(gateway, "tickets.search", {"query": "x"}, request="c", run="r").refused == TOOL_LIMIT
    )


def test_without_a_run_id_the_request_is_the_run() -> None:
    gateway, _, records = make(calls_per_run=1)
    assert call(gateway, "tickets.search", {"query": "a"}, request="a").refused is None
    assert call(gateway, "tickets.search", {"query": "b"}, request="b").refused is None
    assert [r["run_id"] for r in records.records] == ["a", "b"]


def test_only_the_most_recent_runs_are_kept() -> None:
    gateway, _, _ = make(calls_per_run=1, runs_tracked=2)
    assert call(gateway, "tickets.search", {"query": "1"}, request="1", run="old").refused is None
    for name in ("b", "c"):
        call(gateway, "tickets.search", {"query": name}, request=name, run=name)
    # "old" was forgotten, so it starts again from zero: the limit is per process and bounded.
    assert call(gateway, "tickets.search", {"query": "2"}, request="2", run="old").refused is None


# --- running tools ---------------------------------------------------------------------------


def gateway_with(
    run: Any, timeout_ms: int = 5_000, result_max_chars: int = 20_000
) -> tuple[AllowlistToolGateway, Records]:
    config = ToolGatewayConfig.model_validate(
        {
            "limits": {"result_max_chars": result_max_chars},
            "tools": {"tickets.search": {"risk": "read", "timeout_ms": timeout_ms}},
            "allow": {"tenant-a": {"helpdesk-agent": ["tickets.search"]}},
        }
    )
    records = Records()
    return AllowlistToolGateway(
        config, [Tool(ToolSpec(name="tickets.search"), run)], records
    ), records


def test_a_tool_that_takes_too_long_is_refused() -> None:
    async def slow(arguments: dict[str, Any]) -> str:
        await asyncio.sleep(5)
        return "late"

    gateway, records = gateway_with(slow, timeout_ms=20)
    assert call(gateway, "tickets.search").refused == TOOL_TIMEOUT
    assert records.records[0]["reason"] == TOOL_TIMEOUT


def test_a_tool_that_fails_gives_its_error_type_never_its_text() -> None:
    async def broken(arguments: dict[str, Any]) -> str:
        raise ConnectionError(f"could not reach db for {MARKER}")

    gateway, records = gateway_with(broken)
    result = call(gateway, "tickets.search")
    assert (result.refused, result.content) == (TOOL_ERROR, "refused: tool_error")
    assert records.records[0]["error"] == "ConnectionError"
    assert MARKER not in json.dumps(records.records)


def test_a_tool_must_return_text() -> None:
    async def wrong(arguments: dict[str, Any]) -> Any:
        return {"rows": [MARKER]}

    gateway, records = gateway_with(wrong)
    assert call(gateway, "tickets.search").refused == TOOL_ERROR
    assert records.records[0]["error"] == "TypeError"


def test_long_results_are_cut() -> None:
    async def long(arguments: dict[str, Any]) -> str:
        return "x" * 50

    gateway, records = gateway_with(long, result_max_chars=10)
    assert call(gateway, "tickets.search").content == "x" * 10
    assert records.records[0]["truncated"] is True


def test_the_tool_gets_a_copy_of_the_arguments() -> None:
    async def changes(arguments: dict[str, Any]) -> str:
        arguments["query"] = "changed"
        return "ok"

    gateway, _ = gateway_with(changes)
    tool_call = ToolCall(id="c", name="tickets.search", arguments={})
    asyncio.run(gateway.call("tenant-a", AGENT, "r", tool_call))
    assert tool_call.arguments == {}


# --- failing closed --------------------------------------------------------------------------


def test_nothing_runs_while_the_audit_log_cant_be_written() -> None:
    gateway, ran, records = make()
    records.fail = True
    call(gateway, "tickets.search", {"query": "a"}, request="a")  # runs; its record fails
    assert len(ran.calls) == 1
    assert not records.healthy()
    result = call(gateway, "tickets.search", {"query": "b"}, request="b")
    assert result.refused == AUDIT_UNAVAILABLE
    assert len(ran.calls) == 1
    # The first write that succeeds lifts the block, as with Observability's audit gate.
    records.fail = False
    assert call(gateway, "tickets.search", {"query": "c"}, request="c").refused == AUDIT_UNAVAILABLE
    assert call(gateway, "tickets.search", {"query": "d"}, request="d").refused is None
    assert [r["reason"] for r in records.records] == [AUDIT_UNAVAILABLE, None]


def test_a_check_that_fails_refuses_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    gateway, ran, records = make()

    def broken(self: Any, arguments: dict[str, Any]) -> str | None:
        raise RuntimeError(MARKER)

    monkeypatch.setattr("eap_tool_gateway.checks.ArgumentChecks.failure", broken)
    assert call(gateway, "tickets.search", {"query": "x"}).refused == CHECK_FAILED
    assert ran.calls == []
    assert records.records[0]["reason"] == CHECK_FAILED


def test_records_hold_only_ids_codes_and_counts() -> None:
    gateway, _, records = make()
    call(gateway, "tickets.search", {"query": MARKER})
    call(gateway, "tickets.search", {"query": MARKER, "x": MARKER})
    call(gateway, "kb.read", {"path": f"/kb/{MARKER}"})
    text = json.dumps(records.records)
    assert MARKER not in text
    assert "printer" not in text  # nor the result
    # IDs come from the application, not the model, but are still copied only in their form.
    odd = "a name, with spaces"
    principal = Principal(id=odd, roles=("helpdesk-agent",))
    asyncio.run(gateway.call(odd, principal, odd, ToolCall(id="c", name="kb.read")))
    assert records.records[-1]["tenant"] == records.records[-1]["caller"] == "not_recorded"
    assert records.records[-1]["request_id"] == "not_recorded"
    assert all(set(r) == set(records.records[0]) for r in records.records)


def schema_gateway(schema: dict[str, Any]) -> AllowlistToolGateway:
    async def run(arguments: dict[str, Any]) -> str:
        return "ok"

    config = ToolGatewayConfig.model_validate(
        {"tools": {"crm.find": {"risk": "read"}}, "allow": {"t": {"r": ["crm.find"]}}}
    )
    tool = Tool(ToolSpec(name="crm.find", input_schema=schema), run)
    return AllowlistToolGateway(config, [tool], Records())


def refusal(gateway: AllowlistToolGateway, arguments: dict[str, Any]) -> str | None:
    principal = Principal(id="p", roles=("r",))
    return call(gateway, "crm.find", arguments, principal=principal, tenant="t").refused


def test_a_reference_inside_the_schema_works_and_its_object_is_closed() -> None:
    gateway = schema_gateway(
        {
            "type": "object",
            "properties": {"customer": {"$ref": "#/$defs/customer"}},
            "$defs": {"customer": {"type": "object", "properties": {"id": {"type": "string"}}}},
        }
    )
    assert refusal(gateway, {"customer": {"id": "C-1"}}) is None
    assert refusal(gateway, {"customer": {"id": "C-1", "role": "admin"}}) == ARGUMENTS_INVALID


def test_combinators_still_narrow_without_being_closed() -> None:
    # Closing an `allOf` branch would refuse every argument it doesn't list itself.
    gateway = schema_gateway(
        {
            "type": "object",
            "properties": {"id": {"type": "string"}, "email": {"type": "string"}},
            "anyOf": [{"required": ["id"]}, {"required": ["email"]}],
            "allOf": [{"properties": {"id": {"pattern": "^C-[0-9]+$"}}}],
        }
    )
    assert refusal(gateway, {"id": "C-1", "email": "<EMAIL_1>"}) is None
    assert refusal(gateway, {"id": "X"}) == ARGUMENTS_INVALID
    assert refusal(gateway, {}) == ARGUMENTS_INVALID
    assert refusal(gateway, {"id": "C-1", "other": 1}) == ARGUMENTS_INVALID
