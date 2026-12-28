import asyncio
import json
import logging
import runpy
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

# `import ...` sorts before `from ... import ...`, so this order is valid for any layer name.
import eap_contracts as contracts
from eap_contracts import Action, Context, Decision, Message, Principal
from eap_sanitization import (
    DetokenizeLayer,
    InMemoryVault,
    RegexDetector,
    SanitizationConfig,
    SanitizationLayer,
    Scope,
    Selected,
    Span,
    load_layers,
)
from eap_sanitization.layer import INSTRUCTION, mask

EXAMPLES = Path(__file__).parents[1] / "examples"


class BrokenVault(InMemoryVault):
    async def put(self, scope: Scope, label: str, value: str) -> str:
        raise ConnectionError("vault down")

    async def load(self, scope: Scope) -> Mapping[str, str]:
        raise ConnectionError("vault down")


class BrokenDetector:
    async def detect(self, text: str) -> list[Span]:
        raise RuntimeError("service down")


def layers(
    vault: InMemoryVault | None = None, **settings: Any
) -> tuple[SanitizationLayer, DetokenizeLayer, InMemoryVault]:
    vault = vault or InMemoryVault()
    config = SanitizationConfig.model_validate({"detectors": [{"type": "regex"}], **settings})
    pre = SanitizationLayer(config, [Selected(RegexDetector(known_names=("Jane Doe",)))], vault)
    return pre, DetokenizeLayer(vault), vault


def request(*contents: str, **values: Any) -> Context:
    messages = [Message(role="user", content=content) for content in contents]
    return Context(**{"request_id": "r1", "tenant_id": "acme", "messages": messages, **values})


def process(layer: Any, context: Context) -> Decision:
    """As in the pipeline: the layer changes the context it is given."""
    after, decision = asyncio.run(layer.process(context))
    assert after is context
    assert isinstance(decision, Decision)
    return decision


def reply(context: Context, text: str, layer: DetokenizeLayer) -> tuple[str, Decision]:
    context.response = Message(role="assistant", content=text)
    decision = process(layer, context)
    return context.response.content, decision


def stream(
    context: Context, text: str, layer: DetokenizeLayer, size: int = 3
) -> tuple[str, list[Decision]]:
    async def go() -> tuple[str, list[Decision]]:
        out, decisions = "", []
        for start in range(0, len(text), size):
            piece, decision = await layer.process_chunk(context, text[start : start + size])
            out += piece
            decisions.append(decision)
        piece, decision = await layer.flush(context)
        return out + piece, [*decisions, decision]

    return asyncio.run(go())


def seen(context: Context) -> list[str]:
    return [m.content for m in context.messages if m.content != INSTRUCTION]


def findings(context: Context, kind: str) -> dict[str, int]:
    return {f.label: f.count for f in context.findings if f.kind == kind}


# --- Before the model ---


def test_the_layers_implement_the_interfaces() -> None:
    pre, post, _ = layers()
    assert isinstance(pre, contracts.Layer) and pre.stage == "pre"
    assert isinstance(post, contracts.StreamingLayer) and post.stage == "post"
    assert (pre.fail_mode, post.fail_mode) == ("closed", "closed")
    assert layers(timeout_ms=700)[0].timeout_ms == 700


def test_personal_data_is_hidden_from_the_model() -> None:
    pre, _, _ = layers()
    context = request(
        "I'm Jane Doe, a@example.com.", "Use a@example.com or b@example.com, Jane Doe"
    )
    decision = process(pre, context)
    assert seen(context) == [
        "I'm <PERSON_1>, <EMAIL_1>.",
        "Use <EMAIL_1> or <EMAIL_2>, <PERSON_1>",
    ]
    assert decision == Decision.transform("pii_tokenized", "instruction_added")
    assert findings(context, "pii") == {"PERSON": 2, "EMAIL": 3}


def test_text_without_personal_data_is_unchanged() -> None:
    pre, _, _ = layers()
    context = request("What are your opening hours?")
    assert process(pre, context) == Decision.allow()
    assert [m.content for m in context.messages] == ["What are your opening hours?"]
    assert context.findings == []


def test_all_roles_but_system_are_scanned() -> None:
    pre, _, _ = layers()
    roles = ("system", "user", "assistant", "tool")
    context = request(
        messages=[
            Message(role=r, content="a@example.com", tool_call_id="c1" if r == "tool" else None)
            for r in roles
        ]
    )
    process(pre, context)
    assert seen(context) == ["a@example.com", "<EMAIL_1>", "<EMAIL_1>", "<EMAIL_1>"]


def test_the_instruction_comes_after_the_operators_system_messages() -> None:
    pre, _, _ = layers()
    messages = [
        Message(role="system", content="one"),
        Message(role="system", content="two"),
        Message(role="user", content="a@example.com"),
    ]
    context = request(messages=messages)
    process(pre, context)
    assert [m.content for m in context.messages] == ["one", "two", INSTRUCTION, "<EMAIL_1>"]
    assert context.messages[2].role == "system"


def test_strategies_per_label() -> None:
    pre, post, vault = layers(per_label={"CREDIT_CARD": "mask", "PHONE": "redact"})
    context = request("4242 4242 4242 4242, 212-555-0110, a@example.com")
    decision = process(pre, context)
    assert seen(context) == ["****4242, [REDACTED], <EMAIL_1>"]
    assert decision.reasons == (
        "pii_masked",
        "pii_redacted",
        "pii_tokenized",
        "instruction_added",
    )
    assert findings(context, "pii") == {"CREDIT_CARD": 1, "PHONE": 1, "EMAIL": 1}
    values = [v for entries in vault._scopes.values() for v in entries.values.values()]
    assert values == ["a@example.com"]  # only what must be restored is stored


@pytest.mark.parametrize("strategy", ["mask", "redact"])
def test_without_tokens_nothing_is_stored_and_no_instruction_is_added(strategy: str) -> None:
    pre, _, vault = layers(strategy=strategy)
    context = request("a@example.com")
    process(pre, context)
    assert len(context.messages) == 1 and "a@" not in context.messages[0].content
    assert not vault._scopes


@pytest.mark.parametrize(
    ("value", "masked"),
    [
        ("4242 4242 4242 4242", "****4242"),
        ("DE75512108001245126199", "****6199"),
        ("900-12-3456", "****"),  # too short to show part of it
        ("a@example.com", "****"),
    ],
)
def test_mask(value: str, masked: str) -> None:
    assert mask(value) == masked


def test_text_over_the_limit_is_blocked() -> None:
    pre, _, _ = layers(max_chars=10)
    assert process(pre, request("short", "x" * 11)) == Decision.block("text_too_long")


def test_a_failing_detector_or_vault_raises_so_the_pipeline_blocks() -> None:
    vault = InMemoryVault()
    config = SanitizationConfig.model_validate({"detectors": [{"type": "regex"}]})
    both = [Selected(RegexDetector()), Selected(BrokenDetector())]
    with pytest.raises(RuntimeError):
        process(SanitizationLayer(config, both, vault), request("hello"))
    with pytest.raises(ConnectionError):
        process(layers(BrokenVault())[0], request("a@example.com"))
    with pytest.raises(ValueError, match="at least one detector"):
        SanitizationLayer(config, [], vault)


# --- After the model ---


def test_values_are_restored_in_the_reply() -> None:
    pre, post, vault = layers()
    context = request("I'm Jane Doe, a@example.com")
    process(pre, context)
    text, decision = reply(context, "Hi Person 1, I'll write to <EMAIL_1>.", post)
    assert text == "Hi Jane Doe, I'll write to a@example.com."
    assert decision == Decision.transform("pii_restored")
    assert findings(context, "restored") == {"": 2}
    assert not vault._scopes  # a request's values are deleted once they are used


def test_tool_call_arguments_keep_their_placeholders() -> None:
    # Only the Tool Gateway restores values, into the arguments a tool lists (adr/0005).
    pre, post, _ = layers()
    context = request("I'm Jane Doe, a@example.com")
    process(pre, context)
    arguments = {"to": "<EMAIL_1>", "body": "Hi Person 1"}
    call = contracts.ToolCall(id="call-1", name="mail.send", arguments=arguments)
    context.response = Message(
        role="assistant", content="Writing to <EMAIL_1>.", tool_calls=(call,)
    )
    process(post, context)
    assert context.response.content == "Writing to a@example.com."
    assert context.response.tool_calls == (call,)
    assert call.arguments == {"to": "<EMAIL_1>", "body": "Hi Person 1"}


def test_tokens_that_cannot_be_restored_are_flagged() -> None:
    pre, post, _ = layers()
    context = request("a@example.com")
    process(pre, context)
    text, decision = reply(context, "<EMAIL_1> <EMAIL_9> https://x.example/?d=<EMAIL_1>", post)
    assert text == "a@example.com <EMAIL_9> https://x.example/?d=<EMAIL_1>"
    assert decision == Decision.transform("pii_restored", "token_not_restored", "token_in_link")
    assert findings(context, "not_restored") == {"": 1}
    assert findings(context, "not_restored_in_link") == {"": 1}


def test_only_problems_means_flag_and_nothing_means_allow() -> None:
    _, post, _ = layers()
    assert reply(request("hi"), "Hi <PERSON_1>", post)[1] == Decision.flag("token_not_restored")
    assert reply(request("hi"), "Hi", post)[1] == Decision.allow()
    context = request("hi")
    assert process(post, context) == Decision.allow()  # no reply


def test_a_failing_vault_raises_so_the_pipeline_blocks() -> None:
    pre, _, _ = layers()
    context = request("a@example.com")
    process(pre, context)
    broken = DetokenizeLayer(BrokenVault())
    with pytest.raises(ConnectionError):
        reply(context, "<EMAIL_1>", broken)
    with pytest.raises(ConnectionError):
        stream(context, "<EMAIL_1>", broken)


@pytest.mark.parametrize("size", [1, 2, 5, 100])
def test_streamed_replies_are_restored(size: int) -> None:
    pre, post, vault = layers()
    context = request("I'm Jane Doe, a@example.com")
    process(pre, context)
    text, decisions = stream(
        context, "Hi <PERSON_1>, see <EMAIL_1> or <EMAIL_7>. Bye, Person 1!", post, size
    )
    assert text == "Hi Jane Doe, see a@example.com or <EMAIL_7>. Bye, Jane Doe!"
    assert contracts.strongest(d.action for d in decisions) is Action.TRANSFORM
    assert "token_not_restored" in {reason for d in decisions for reason in d.reasons}
    assert findings(context, "restored") == {"": 3}
    assert findings(context, "not_restored") == {"": 1}
    assert post.name not in context.metadata
    assert not vault._scopes


def test_an_empty_stream() -> None:
    _, post, _ = layers()
    assert stream(request("hi"), "", post) == ("", [Decision.allow()])


def test_values_are_never_in_the_metadata() -> None:
    pre, post, _ = layers()
    context = request("I'm Jane Doe, a@example.com")
    process(pre, context)

    async def go() -> None:
        for piece in ("Hi <PERSON_1>, see <EMA", "IL_1> and so on and on and on and on"):
            await post.process_chunk(context, piece)
            kept = json.dumps(context.metadata)
            assert "Jane" not in kept and "a@example.com" not in kept

    asyncio.run(go())


# --- Scopes ---


def test_requests_do_not_share_values_even_with_the_same_request_id() -> None:
    pre, post, _ = layers()
    first, second = request("a@example.com"), request("b@example.com")
    process(pre, first)
    process(pre, second)
    assert seen(first) == seen(second) == ["<EMAIL_1>"]
    assert reply(second, "<EMAIL_1>", post)[0] == "b@example.com"
    assert reply(first, "<EMAIL_1>", post)[0] == "a@example.com"


def test_a_caller_cannot_choose_the_scope() -> None:
    pre, post, _ = layers()
    first = request("a@example.com")
    process(pre, first)
    other = request("b@example.com", metadata=first.metadata)
    process(pre, other)
    assert reply(other, "<EMAIL_1>", post)[0] == "b@example.com"


def session(content: str, **values: Any) -> Context:
    metadata = {"sanitization": {"session_id": "s1"}}
    defaults = {"principal": Principal(id="ana"), "metadata": metadata}
    return request(content, **{**defaults, **values})


def test_a_session_keeps_its_tokens_between_requests() -> None:
    pre, post, vault = layers(scope="session")
    first = session("a@example.com")
    process(pre, first)
    reply(first, "<EMAIL_1>", post)
    assert vault._scopes

    second = session("Is <EMAIL_1> the same as b@example.com?")
    process(pre, second)
    assert seen(second) == ["Is <EMAIL_1> the same as <EMAIL_2>?"]
    assert reply(second, "<EMAIL_1> <EMAIL_2>", post)[0] == "a@example.com b@example.com"

    third = session("And <EMAIL_1>?")
    assert process(pre, third) == Decision.transform("instruction_added")
    assert third.metadata["sanitization"]["session_id"] == "s1"


@pytest.mark.parametrize(
    "changes",
    [
        {"tenant_id": "other"},
        {"principal": Principal(id="bob")},
        {"metadata": {"sanitization": {"session_id": "s2"}}},
        {"principal": None},
        {"principal": Principal(id="")},
        {"metadata": {}},
        {"metadata": {"sanitization": {"session_id": ""}}},
        {"metadata": {"sanitization": {"session_id": 1}}},
        {"metadata": {"sanitization": "s1"}},
    ],
)
def test_another_session_sees_nothing(changes: dict[str, Any]) -> None:
    pre, post, _ = layers(scope="session")
    process(pre, session("a@example.com"))
    other = session("<EMAIL_1>", **changes)
    process(pre, other)
    text, decision = reply(other, "<EMAIL_1>", post)
    assert text == "<EMAIL_1>"
    assert decision == Decision.flag("token_not_restored")


@pytest.mark.parametrize(
    "values",
    [
        {"principal": Principal(id="")},
        {"principal": None},
        {"metadata": {"sanitization": {"session_id": ""}}},
        {"metadata": {"sanitization": {"session_id": 1}}},
        {"metadata": {"sanitization": {"session_id": None}}},
    ],
)
def test_an_incomplete_session_is_not_a_shared_session(values: dict[str, Any]) -> None:
    pre, post, _ = layers(scope="session")
    process(pre, session("a@example.com", **values))
    other = session("hello", **values)
    process(pre, other)
    assert reply(other, "<EMAIL_1>", post)[0] == "<EMAIL_1>"


def test_the_session_is_ignored_unless_it_is_configured() -> None:
    pre, post, _ = layers()
    process(pre, session("a@example.com"))
    other = session("hello")
    process(pre, other)
    assert reply(other, "<EMAIL_1>", post)[0] == "<EMAIL_1>"


def test_the_tenant_comes_from_the_pipeline_not_the_metadata() -> None:
    pre, post, _ = layers()
    context = request("a@example.com")
    process(pre, context)
    context.tenant_id = "other"
    assert reply(context, "<EMAIL_1>", post)[0] == "<EMAIL_1>"


# --- From the config file ---


def test_load_layers_from_the_example() -> None:
    custom = runpy.run_path(str(EXAMPLES / "employee_id.py"))["EmployeeIdDetector"]
    pre, post = load_layers(EXAMPLES / "sanitization.yaml", {"employee_id": custom})
    context = request("Jane Doe, EMP-123456, 4242424242424242")
    process(pre, context)
    assert seen(context) == ["<PERSON_1>, <EMPLOYEE_ID_1>, ****4242"]
    assert reply(context, "Employee ID 1 is Person 1", post)[0] == "EMP-123456 is Jane Doe"


def test_load_layers_uses_the_given_vault_and_the_configured_expiry(tmp_path: Path) -> None:
    path = tmp_path / "sanitization.yaml"
    path.write_text(
        "sanitization: {vault_ttl_seconds: 7, detectors: [{type: regex}]}", encoding="utf-8"
    )
    vault = InMemoryVault()
    pre, post = load_layers(path, vault=vault)
    assert pre._vault is post._vault is vault
    pre, post = load_layers(path)
    assert pre._vault is post._vault
    assert isinstance(pre._vault, InMemoryVault) and pre._vault._ttl == 7


def test_nothing_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="eap_sanitization")
    pre, post, _ = layers()
    context = request("a@example.com")
    process(pre, context)
    reply(context, "<EMAIL_1>", post)
    assert "example.com" not in caplog.text
