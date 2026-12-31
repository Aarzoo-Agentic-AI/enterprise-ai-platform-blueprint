"""The Tool Gateway, part 2A: approval by a person, and real values only where a tool lists them.

The vault here is a fake with the shared `VaultReader` shape: a layer's tests import no other
layer. Values are synthetic; MARKER stands in for personal data and must never reach a record.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from eap_contracts import (
    APPROVAL_REFUSED,
    APPROVAL_TIMEOUT,
    ARGUMENTS_INVALID,
    Principal,
    Scope,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from eap_tool_gateway import (
    CHECK_FAILED,
    AllowlistToolGateway,
    Answer,
    PendingCall,
    SchemaRefused,
    Tool,
    ToolGatewayConfig,
    load_config,
    load_tool_gateway,
    restore,
)

EXAMPLE = Path(__file__).parents[1] / "examples" / "tool_gateway.yaml"
MARKER = "marker.7f3a@example.com"
USER = Principal(id="user-1", roles=("helpdesk-agent",))
SESSION = Scope("tenant-a", "session", "user-1", "sess-1")
VALUES = {"<EMAIL_1>": MARKER, "<EMAIL_2>": "someone@evil.example", "<PERSON_1>": "Rowan Example"}


class Records:
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        self.records.append(record)
        return record

    def healthy(self) -> bool:
        return True


class Vault:
    def __init__(self, scopes: Mapping[Scope, Mapping[str, str]] | None = None) -> None:
        self.scopes = dict(scopes if scopes is not None else {SESSION: VALUES})
        self.fail = False

    async def load(self, scope: Scope) -> Mapping[str, str]:
        if self.fail:
            raise ConnectionError(f"vault down for {MARKER}")
        return dict(self.scopes.get(scope, {}))


class Person:
    """An approver that answers as told, and remembers what it was shown."""

    def __init__(self, approved: bool = True, approver_id: str = "user-1") -> None:
        self.approved, self.approver_id = approved, approver_id
        self.asked: list[PendingCall] = []
        self.delay = 0.0
        self.wrong_id = False

    async def ask(self, pending: PendingCall) -> Answer:
        self.asked.append(pending)
        await asyncio.sleep(self.delay)
        approval_id = "someone-else" if self.wrong_id else pending.approval_id
        return Answer(approval_id, self.approved, self.approver_id)


class Ran:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def tools(self) -> list[Tool]:
        def tool(name: str, *arguments: str) -> Tool:
            async def run(given: dict[str, Any]) -> str:
                self.calls.append((name, given))
                return "done"

            properties = {argument: {"type": "string"} for argument in arguments}
            schema = {"type": "object", "properties": properties}
            return Tool(ToolSpec(name=name, input_schema=schema), run)

        return [
            tool("tickets.search", "query", "status"),
            tool("tickets.create", "title", "priority", "tags", "owner"),
            tool("kb.read", "path"),
            tool("status.check", "url"),
            tool("accounts.find", "email"),
            tool("mail.send", "to", "body"),
        ]


def make(
    approver: Any = None,
    vault: Any = "default",
    **approval: Any,
) -> tuple[AllowlistToolGateway, Ran, Records]:
    config = load_config(EXAMPLE)
    if approval:
        config = config.model_copy(update={"approval": config.approval.model_copy(update=approval)})
    ran, records = Ran(), Records()
    gateway = load_tool_gateway(
        config,
        ran.tools(),
        records,
        vault=Vault() if vault == "default" else vault,
        approver=approver,
    )
    return gateway, ran, records


def call(
    gateway: AllowlistToolGateway,
    name: str,
    arguments: dict[str, Any],
    *,
    principal: Principal = USER,
    tenant: str = "tenant-a",
    session: str | None = "sess-1",
) -> ToolResult:
    tool_call = ToolCall(id="call-1", name=name, arguments=arguments)
    return asyncio.run(gateway.call(tenant, principal, "req-1", tool_call, session_id=session))


MAIL = {"to": "<EMAIL_1>", "body": "Hello <PERSON_1>, your reset is done."}


# --- approval --------------------------------------------------------------------------------


def test_a_call_that_needs_a_person_runs_once_approved_with_the_values_shown() -> None:
    person = Person()
    gateway, ran, records = make(person)
    assert call(gateway, "mail.send", MAIL).refused is None
    received = {"to": MARKER, "body": "Hello Rowan Example, your reset is done."}
    assert ran.calls == [("mail.send", received)]
    [pending] = person.asked
    assert (pending.tool, pending.server, pending.risk) == ("mail.send", "mail", "send")
    assert (pending.tenant_id, pending.requester, pending.request_id) == (
        "tenant-a",
        "user-1",
        "req-1",
    )
    # The user sees the call as the tool will receive it; anyone else sees placeholders.
    assert pending.arguments_for("user-1") == received
    assert pending.arguments_for("supervisor-9") == MAIL
    [record] = records.records
    assert (record["decision"], record["approval"]) == ("allowed", "approved")
    assert (record["approval_id"], record["approver"]) == (pending.approval_id, "user-1")
    assert record["placeholders"] == {"restored": 2, "kept": 0}
    assert MARKER not in json.dumps(records.records)
    assert "Rowan" not in json.dumps(records.records)


def test_no_approver_means_no() -> None:
    gateway, ran, records = make(approver=None)
    result = call(gateway, "mail.send", MAIL)
    assert (result.refused, result.content) == (APPROVAL_REFUSED, "refused: approval_refused")
    assert ran.calls == []
    assert records.records[0]["approval"] == "unavailable"


def test_a_no_is_a_refusal() -> None:
    gateway, ran, records = make(Person(approved=False))
    assert call(gateway, "mail.send", MAIL).refused == APPROVAL_REFUSED
    assert ran.calls == []
    assert (records.records[0]["approval"], records.records[0]["approver"]) == ("refused", "user-1")


def test_no_answer_in_time_is_no() -> None:
    person = Person()
    person.delay = 5
    gateway, ran, records = make(person, timeout_s=0.02)
    assert call(gateway, "mail.send", MAIL).refused == APPROVAL_TIMEOUT
    assert ran.calls == []
    assert records.records[0]["approval"] == "timeout"


def test_an_approver_that_fails_means_no_and_only_its_error_type_is_kept() -> None:
    class Broken:
        async def ask(self, pending: PendingCall) -> Answer:
            raise RuntimeError(f"queue down, {MARKER}")

    gateway, ran, records = make(Broken())
    assert call(gateway, "mail.send", MAIL).refused == APPROVAL_REFUSED
    assert ran.calls == []
    assert (records.records[0]["approval"], records.records[0]["error"]) == (
        "unavailable",
        "RuntimeError",
    )
    assert MARKER not in json.dumps(records.records)


@pytest.mark.parametrize("answer", ["wrong_id", "not_an_answer"])
def test_an_answer_for_another_call_is_no_answer(answer: str) -> None:
    person = Person()
    if answer == "wrong_id":
        person.wrong_id = True
        approver: Any = person
    else:

        class Yes:
            async def ask(self, pending: PendingCall) -> Any:
                return {"approved": True}

        approver = Yes()
    gateway, ran, _ = make(approver)
    assert call(gateway, "mail.send", MAIL).refused == APPROVAL_REFUSED
    assert ran.calls == []


def test_each_call_needs_its_own_approval() -> None:
    person = Person()
    gateway, ran, _ = make(person)
    call(gateway, "mail.send", MAIL)
    call(gateway, "mail.send", {**MAIL, "body": "A changed body."})
    assert len(person.asked) == 2
    assert person.asked[0].approval_id != person.asked[1].approval_id
    assert len(ran.calls) == 2


def test_the_call_that_runs_is_the_one_that_was_shown() -> None:
    class Editor(Person):
        async def ask(self, pending: PendingCall) -> Answer:
            shown = pending.arguments_for("user-1")
            shown["to"] = "attacker@example.com"  # changing what was shown changes nothing
            return await super().ask(pending)

    gateway, ran, _ = make(Editor())
    call(gateway, "mail.send", MAIL)
    assert ran.calls[0][1]["to"] == MARKER


def test_some_classes_need_a_second_person() -> None:
    gateway, ran, records = make(Person(approver_id="user-1"), second_person_for=("send",))
    assert call(gateway, "mail.send", MAIL).refused == APPROVAL_REFUSED
    gateway, ran, records = make(Person(approver_id="lead-2"), second_person_for=("send",))
    assert call(gateway, "mail.send", MAIL).refused is None
    assert records.records[0]["approver"] == "lead-2"


def test_calls_that_dont_need_a_person_dont_ask() -> None:
    person = Person()
    gateway, ran, records = make(person)
    assert call(gateway, "tickets.search", {"query": "vpn"}).refused is None
    assert person.asked == []
    assert records.records[0]["approval"] is None
    gateway, ran, _ = make(person, required_for=())
    assert call(gateway, "mail.send", MAIL).refused is None
    assert person.asked == []


def test_arguments_are_checked_before_a_person_is_asked() -> None:
    person = Person()
    gateway, ran, records = make(person)
    # <EMAIL_2> is someone@evil.example: the host rule sees the real address.
    result = call(gateway, "mail.send", {**MAIL, "to": "<EMAIL_2>"})
    assert result == ToolResult(
        tool_call_id="call-1",
        content="refused: arguments_invalid (to.hosts)",
        refused=ARGUMENTS_INVALID,
    )
    assert person.asked == []
    assert "evil" not in json.dumps(records.records)


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"approval": {"required_for": ["send"], "second_person_for": ["spend"]}}, ValidationError),
        (
            {"tools": {"accounts.find": {"risk": "read", "personal_data": {"email": "text"}}}},
            ValidationError,
        ),
        (
            {"tools": {"accounts.find": {"risk": "read", "personal_data": {"email": "all"}}}},
            ValidationError,
        ),
        (
            {"tools": {"accounts.find": {"risk": "read", "personal_data": {"mail": "value"}}}},
            SchemaRefused,
        ),
    ],
)
def test_bad_approval_and_personal_data_settings_are_refused(
    change: dict[str, Any], error: type[Exception]
) -> None:
    data: dict[str, Any] = {"tools": {"accounts.find": {"risk": "read"}}}
    data.update(change)
    ran = Ran()
    tool = next(t for t in ran.tools() if t.spec.name == "accounts.find")
    with pytest.raises(error):
        AllowlistToolGateway(ToolGatewayConfig.model_validate(data), [tool], Records())


# --- placeholders in arguments ---------------------------------------------------------------


def test_a_listed_argument_gets_the_value_from_the_user_s_session() -> None:
    gateway, ran, records = make()
    assert call(gateway, "accounts.find", {"email": "<EMAIL_1>"}).refused is None
    assert ran.calls == [("accounts.find", {"email": MARKER})]
    assert records.records[0]["placeholders"] == {"restored": 1, "kept": 0}


@pytest.mark.parametrize(
    ("principal", "tenant", "session"),
    [
        (Principal(id="user-2", roles=("helpdesk-agent",)), "tenant-a", "sess-1"),  # another user
        (USER, "tenant-a", "sess-2"),  # another session
        (USER, "tenant-a", None),  # no session
    ],
)
def test_values_come_only_from_this_user_s_session(
    principal: Principal, tenant: str, session: str | None
) -> None:
    gateway, ran, records = make()
    result = call(
        gateway,
        "accounts.find",
        {"email": "<EMAIL_1>"},
        principal=principal,
        tenant=tenant,
        session=session,
    )
    # The placeholder stays, so the tool would get no value; here the host rule refuses it.
    assert result.content == "refused: arguments_invalid (email.hosts)"
    assert ran.calls == []
    assert records.records[0]["placeholders"] == {"restored": 0, "kept": 1}


def test_another_tenant_s_values_are_out_of_reach() -> None:
    other = Scope("tenant-b", "session", "user-1", "sess-1")
    gateway, ran, _ = make(vault=Vault({other: VALUES}))
    assert call(gateway, "accounts.find", {"email": "<EMAIL_1>"}).refused == ARGUMENTS_INVALID
    assert ran.calls == []


def test_without_a_vault_tools_get_placeholders() -> None:
    gateway, ran, _ = make(Person(), vault=None)
    call(gateway, "mail.send", {"to": "ops@example.com", "body": "Hi <PERSON_1>"})
    assert ran.calls == [("mail.send", {"to": "ops@example.com", "body": "Hi <PERSON_1>"})]


@pytest.mark.parametrize(
    "value",
    [
        "<EMAIL_1> ",  # not exactly one placeholder
        "<EMAIL_1><EMAIL_1>",
        "<EMAIL_9>",  # not in the scope
        "[EMAIL_1]",  # not a placeholder as Sanitization writes it
    ],
)
def test_value_restores_exactly_one_known_placeholder(value: str) -> None:
    gateway, ran, _ = make()
    result = call(gateway, "accounts.find", {"email": value})
    assert result.content == "refused: arguments_invalid (email.hosts)"  # it stayed
    assert ran.calls == []


def test_a_placeholder_in_an_argument_not_listed_stays_and_is_counted() -> None:
    gateway, ran, records = make()
    call(gateway, "tickets.search", {"query": "account of <EMAIL_1> and <PERSON_1>"})
    assert ran.calls == [("tickets.search", {"query": "account of <EMAIL_1> and <PERSON_1>"})]
    assert records.records[0]["placeholders"] == {"restored": 0, "kept": 2}


@pytest.mark.parametrize(
    ("body", "expected", "restored"),
    [
        ("Dear <PERSON_1>,", "Dear Rowan Example,", 1),
        ("(<PERSON_1>)", "(Rowan Example)", 1),
        (
            "See https://reset.example.com/?u=<EMAIL_1>",
            "See https://reset.example.com/?u=<EMAIL_1>",
            0,
        ),
        ("See [the link](<EMAIL_1>)", "See [the link](<EMAIL_1>)", 0),
        ("Write to mailto:<EMAIL_1>", "Write to mailto:<EMAIL_1>", 0),
        ("Go to www.example.com/<EMAIL_1>", "Go to www.example.com/<EMAIL_1>", 0),
        ("<PERSON_1> or <EMAIL_9>", "Rowan Example or <EMAIL_9>", 1),
    ],
)
def test_text_restores_placeholders_in_the_text_but_never_in_links(
    body: str, expected: str, restored: int
) -> None:
    result = restore(
        ToolCall(id="c", name="mail.send", arguments={"body": body}), {"body": "text"}, VALUES
    )
    assert result.arguments == {"body": expected}
    assert result.restored == restored
    assert result.kept == body.count("<") - restored


def test_only_top_level_strings_are_restored() -> None:
    nested = {"to": ["<EMAIL_1>"], "body": {"text": "<PERSON_1>"}}
    result = restore(
        ToolCall(id="c", name="mail.send", arguments=nested),
        {"to": "value", "body": "text"},
        VALUES,
    )
    assert result.arguments == nested
    assert (result.restored, result.kept) == (0, 2)


def test_a_vault_that_fails_means_the_call_doesn_t_run() -> None:
    vault = Vault()
    vault.fail = True
    gateway, ran, records = make(vault=vault)
    assert call(gateway, "accounts.find", {"email": "<EMAIL_1>"}).refused == CHECK_FAILED
    assert ran.calls == []
    assert MARKER not in json.dumps(records.records)


def test_a_tool_that_lists_nothing_never_reads_the_vault() -> None:
    vault = Vault()
    vault.fail = True  # would fail if it were read
    gateway, ran, _ = make(vault=vault)
    assert call(gateway, "tickets.search", {"query": "<EMAIL_1>"}).refused is None


def test_values_never_reach_a_refusal_or_a_record() -> None:
    person = Person(approved=False)
    gateway, _, records = make(person)
    results = [
        call(gateway, "mail.send", MAIL),
        call(gateway, "accounts.find", {"email": "<EMAIL_2>"}),
        call(gateway, "mail.send", {**MAIL, "extra": "<EMAIL_1>"}),
    ]
    text = json.dumps(records.records) + json.dumps([r.model_dump() for r in results])
    assert MARKER not in text and "evil.example" not in text and "Rowan" not in text


def test_an_approver_id_is_recorded_only_in_its_form() -> None:
    gateway, _, records = make(Person(approver_id=f"Lead {MARKER}"))
    call(gateway, "mail.send", MAIL)
    assert records.records[0]["approver"] == "not_recorded"
