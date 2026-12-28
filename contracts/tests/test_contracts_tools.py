"""Tool calls in the contracts (adr/0005)."""

import math

import pytest
from pydantic import ValidationError

import eap_contracts
from eap_contracts import (
    TOOL_REFUSALS,
    Completion,
    Context,
    Message,
    StreamChunk,
    ToolCall,
    ToolResult,
    ToolSpec,
)

CALL = ToolCall(id="call-1", name="tickets.search", arguments={"ticket_id": "T-1"})


# --- Names and arguments


@pytest.mark.parametrize("name", ["search", "tickets.search", "mail-v2.send_mail"])
def test_tool_names_are_a_tool_or_a_server_and_a_tool(name: str) -> None:
    assert ToolCall(id="c", name=name).name == ToolSpec(name=name).name == name


@pytest.mark.parametrize("name", ["", "a.b.c", "tickets search", "tickets/search", "x" * 65])
def test_other_tool_names_are_refused(name: str) -> None:
    with pytest.raises(ValidationError):
        ToolCall(id="c", name=name)
    with pytest.raises(ValidationError):
        ToolSpec(name=name)


@pytest.mark.parametrize("call_id", ["", "call 1", "call/1", "c" * 65])
def test_call_ids_are_short_codes(call_id: str) -> None:
    with pytest.raises(ValidationError):
        ToolCall(id=call_id, name="search")
    with pytest.raises(ValidationError):
        ToolResult(tool_call_id=call_id)
    with pytest.raises(ValidationError):
        Message(role="tool", content="x", tool_call_id=call_id)


@pytest.mark.parametrize("arguments", [{"a": {1, 2}}, {"a": math.nan}, {"a": object()}])
def test_arguments_must_be_a_json_object(arguments: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ToolCall(id="c", name="search", arguments=arguments)


def test_texts_are_every_string_in_the_arguments_in_order() -> None:
    call = ToolCall(
        id="c",
        name="mail.send",
        arguments={"to": "<EMAIL_1>", "count": 2, "parts": [{"body": "one"}, "two"], "ok": True},
    )
    assert call.texts() == ["<EMAIL_1>", "one", "two"]


def test_a_tool_takes_an_object() -> None:
    assert ToolSpec(name="search").input_schema == {"type": "object", "properties": {}}
    with pytest.raises(ValidationError):
        ToolSpec(name="search", input_schema={"type": "string"})


# --- Messages


def test_a_reply_carries_tool_calls_and_a_tool_message_carries_one_result() -> None:
    reply = Message(role="assistant", content="", tool_calls=(CALL,))
    result = Message(role="tool", content="open", tool_call_id=CALL.id)
    assert reply.tool_calls == (CALL,)
    assert result.tool_call_id == "call-1"


def test_only_a_reply_has_tool_calls() -> None:
    for role in ("system", "user", "tool"):
        with pytest.raises(ValidationError):
            Message(role=role, content="", tool_calls=(CALL,), tool_call_id="call-1")


def test_a_tool_message_and_only_a_tool_message_has_a_call_id() -> None:
    with pytest.raises(ValidationError):
        Message(role="tool", content="open")
    for role in ("system", "user", "assistant"):
        with pytest.raises(ValidationError):
            Message(role=role, content="x", tool_call_id="call-1")


def test_requests_without_tools_are_unchanged() -> None:
    context = Context(request_id="r", tenant_id="t", messages=[Message(role="user", content="x")])
    assert context.tools == ()
    assert Completion(text="x").tool_calls == StreamChunk().tool_calls == ()


def test_a_reply_can_end_to_call_tools() -> None:
    whole = Completion(text="", tool_calls=(CALL,), finish_reason="tool_calls")
    assert whole.finish_reason == "tool_calls"


# --- Refusals


def test_the_refusal_reasons_are_shared_names() -> None:
    assert TOOL_REFUSALS == {
        "tool_not_allowed",
        "arguments_invalid",
        "approval_refused",
        "approval_timeout",
        "server_changed",
        "tool_limit",
    }
    exported = {getattr(eap_contracts, name) for name in eap_contracts.__all__ if name.isupper()}
    assert exported >= TOOL_REFUSALS


def test_a_refused_result_says_why_by_code() -> None:
    result = ToolResult(tool_call_id="call-1", refused="tool_not_allowed")
    assert (result.content, result.refused) == ("", "tool_not_allowed")


@pytest.mark.parametrize("reason", ["", "Not allowed: mail.send to bob@example.com", "x" * 65])
def test_a_refusal_is_a_code_never_text(reason: str) -> None:
    with pytest.raises(ValidationError):
        ToolResult(tool_call_id="call-1", refused=reason)
