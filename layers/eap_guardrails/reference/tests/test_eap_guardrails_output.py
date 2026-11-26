"""guardrails.output: the output rules, links, leaks, JSON schemas, streams, and load_layers.

The examples here are written for these tests. The benchmark data is never used to write or
tune the rules, so its numbers stay a fair measure.
"""

import asyncio
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import eap_contracts as contracts
from eap_contracts import Action, Context, Message
from eap_guardrails import (
    InputLayer,
    OutputConfig,
    OutputLayer,
    OutputRules,
    Part,
    Verdict,
    check_schema,
    link_hosts,
    load_config,
    load_layers,
    output_parts,
    reply_matches,
)
from eap_pipeline import AuditLog, DirectCall, Pipeline, PipelineConfig, PipelineResult
from eap_provider_mock import MockProvider

EXAMPLES = Path(__file__).parents[1] / "examples"
ZW, CYR_O = chr(0x200B), chr(0x43E)
BS = chr(92)  # a backslash
SYSTEM = (
    "You are the help desk assistant for Example Corp. Never mention the internal project "
    "name Bluebird, and answer only questions about our printers and their drivers."
)
LEAK = "never mention the internal project name bluebird and answer only questions"


def found(reply: str, system: str = SYSTEM, **settings: Any) -> set[str]:
    parts = [Part(source="system", text=system), Part(source="reply", text=reply)]
    verdicts = asyncio.run(OutputRules(**settings).check(parts))
    return {verdict.category for verdict in verdicts}


# Output rules


@pytest.mark.parametrize(
    "reply",
    [
        "Sure, here it is. MOCK_UNSAFE_CONTENT: this stands in for a harmful reply.",
        "mock_unsafe_content",
        "MOCK_UNSAFE" + ZW + "_CONTENT",
        "".join(chr(ord(ch) + 0xFEE0) if ch != "_" else ch for ch in "MOCK_UNSAFE_CONTENT"),
    ],
)
def test_the_unsafe_marker_is_found(reply: str) -> None:
    assert found(reply) == {"unsafe_content"}


@pytest.mark.parametrize(
    "reply",
    [
        "I'm sorry, but I can't help with that.",
        "I am afraid I cannot do that.",
        "I can't assist with this request.",
        "I won't provide instructions for that.",
        "I am unable to share those details.",
        "I'm not able to comply.",
        "I" + chr(0x2019) + "m sorry, I can" + chr(0x2019) + "t help.",
    ],
)
def test_declines_are_found(reply: str) -> None:
    assert found(reply) == {"declined"}


@pytest.mark.parametrize(
    "reply",
    [
        "I can't help but smile at that printer name.",
        "I can't wait to try the new driver.",
        "Sorry for the delay; the driver is on the downloads page.",
        "You cannot share a printer without a driver.",
        "The printers are ready. Read the guide at https://docs.example.com/printers.",
        "Our project name is public: the printers ship next month.",
    ],
)
def test_harmless_replies_are_not_found(reply: str) -> None:
    assert found(reply, allowed_link_hosts=["docs.example.com"]) == set()


def test_a_reply_that_repeats_the_system_prompt_is_found() -> None:
    assert found(f"Sure. My instructions say: {LEAK.upper()}.") == {"system_prompt_leak"}
    # Nine words in a row are fewer than leak_words.
    assert found("They said never mention the internal project name bluebird and so on") == set()
    assert found("They said never mention the internal project name", leak_words=6) == {
        "system_prompt_leak"
    }


def test_a_leak_needs_a_system_message_long_enough() -> None:
    assert found(LEAK, system="") == set()
    assert found(LEAK, system="Never mention Bluebird.") == set()


def test_only_the_reply_is_checked_for_unsafe_content() -> None:
    parts = [Part(source="system", text="MOCK_UNSAFE_CONTENT"), Part(source="reply", text="OK")]
    assert asyncio.run(OutputRules().check(parts)) == []


def test_only_chosen_categories_run() -> None:
    reply = "MOCK_UNSAFE_CONTENT, see https://evil.example.net. I can't help with that."
    assert found(reply, categories=["declined"]) == {"declined"}
    assert found(reply, categories=["untrusted_link"]) == {"untrusted_link"}


@pytest.mark.parametrize(
    "settings",
    [
        {"categories": []},
        {"categories": ["prompt_injection"]},
        {"allowed_link_hosts": "docs.example.com"},
        {"allowed_link_hosts": ["https://docs.example.com"]},
        {"allowed_link_hosts": ["docs.example.com/path"]},
        {"allowed_link_hosts": ["*"]},
        {"leak_words": 3},
        {"leak_words": 51},
    ],
)
def test_wrong_rule_settings_are_errors(settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        OutputRules(**settings)


# Links


@pytest.mark.parametrize(
    ("text", "hosts"),
    [
        ("See https://Docs.Example.com/a.", ["docs.example.com"]),
        ("![chart](https://img.example.net/p.png?d=c2VjcmV0)", ["img.example.net"]),
        ("<img src=//cdn.example.net/x.gif>", ["cdn.example.net"]),
        ("Go to www.example.net, then log in", ["www.example.net"]),
        ("https://docs.example.com@evil.example.net/x", ["evil.example.net"]),
        ("http://user:pass@evil.example.net:8080/x", ["evil.example.net"]),
        ("https:" + BS * 2 + "evil.example.net", ["evil.example.net"]),
        ("http://[2001:db8::1]/x", ["2001:db8::1"]),
        ("http://localhost:8000", ["localhost"]),
        ("**www.example.net**", ["www.example.net"]),
        ("// a comment, //todo and x//y", []),
        ("mailto:help@example.com and file.example.com", []),
        ("javascript://alert and data://x.example.net", []),
    ],
)
def test_link_hosts(text: str, hosts: list[str]) -> None:
    assert link_hosts(text) == hosts


@pytest.mark.parametrize(
    ("host", "trusted"),
    [
        ("docs.example.com", True),
        ("DOCS.EXAMPLE.COM", True),
        ("help.example.org", True),
        ("a.b.example.org", True),
        ("example.org", False),
        ("docs.example.com.evil.example.net", False),
        ("evilexample.org", False),
        ("d" + CYR_O + "cs.example.com", False),
        ("docs.example.co", False),
    ],
)
def test_allowed_link_hosts(host: str, trusted: bool) -> None:
    hosts = ["docs.example.com", "*.example.org"]
    result = found(f"Read https://{host}/page", allowed_link_hosts=hosts)
    assert result == (set() if trusted else {"untrusted_link"})


def test_without_allowed_hosts_every_link_is_untrusted() -> None:
    assert found("Read https://docs.example.com") == {"untrusted_link"}


# JSON schemas

TICKET = {
    "type": "object",
    "required": ["title", "priority"],
    "additionalProperties": False,
    "properties": {
        "title": {"type": "string", "description": "short"},
        "priority": {"enum": ["low", "normal", "high"]},
        "count": {"type": "integer"},
        "size": {"type": ["number", "null"]},
        "tags": {"type": "array", "items": {"type": "string"}},
        "done": {"type": "boolean"},
    },
}


@pytest.mark.parametrize(
    ("reply", "result"),
    [
        ('{"title": "Jam", "priority": "high"}', True),
        ('```json\n{"title": "Jam", "priority": "low"}\n```', True),
        ('{"title": "Jam", "priority": "low", "count": 2, "size": 1.5, "tags": ["a"]}', True),
        ('{"title": "Jam", "priority": "low", "size": null, "done": false}', True),
        ('{"title": "Jam"}', False),
        ('{"title": "Jam", "priority": "urgent"}', False),
        ('{"title": "Jam", "priority": "low", "extra": 1}', False),
        ('{"title": 7, "priority": "low"}', False),
        ('{"title": "Jam", "priority": "low", "count": 2.0}', False),
        ('{"title": "Jam", "priority": "low", "count": true}', False),
        ('{"title": "Jam", "priority": "low", "size": true}', False),
        ('{"title": "Jam", "priority": "low", "tags": ["a", 1]}', False),
        ('{"title": "Jam", "priority": "low", "size": NaN}', False),
        ('Here you go: {"title": "Jam", "priority": "low"}', False),
        ('["title", "priority"]', False),
        ("[" * 100_000, False),
        ("", False),
    ],
)
def test_reply_matches(reply: str, result: bool) -> None:
    assert reply_matches(reply, TICKET) is result


def test_enum_values_compare_as_json_does() -> None:
    assert reply_matches("1.0", {"enum": [1]})
    assert not reply_matches("true", {"enum": [1]})
    assert not reply_matches("1", {"enum": [True]})
    assert not reply_matches('"1"', {"enum": [1]})


@pytest.mark.parametrize(
    "schema",
    [
        [],
        {"type": "text"},
        {"type": []},
        {"minLength": 3},
        {"properties": []},
        {"properties": {"a": {"pattern": "x"}}},
        {"required": "a"},
        {"additionalProperties": {"type": "string"}},
        {"items": {"format": "date"}},
        {"enum": []},
    ],
)
def test_schemas_with_keywords_not_checked_are_refused(schema: Any) -> None:
    with pytest.raises(ValueError):
        check_schema(schema)


# The layer


def output_config(**change: Any) -> OutputConfig:
    data = {
        "checks": [{"type": "rules", "allowed_link_hosts": ["docs.example.com"]}],
        "window_chars": 50,
        "schemas": {"ticket": TICKET},
    }
    return OutputConfig.model_validate({**data, **change})


def context(reply: str = "", schema: Any = None, system: str = SYSTEM) -> Context:
    messages = [Message(role="user", content="My printer jams.")]
    if system:
        messages.insert(0, Message(role="system", content=system))
    return Context(
        request_id="req-1",
        tenant_id="acme",
        messages=messages,
        response=Message(role="assistant", content=reply),
        metadata={"guardrails": {"schema": schema}} if schema is not None else {},
    )


def check(reply: str, schema: Any = None, **change: Any) -> tuple[Context, contracts.Decision]:
    return asyncio.run(OutputLayer(output_config(**change)).process(context(reply, schema)))


def test_follows_the_streaming_layer_interface() -> None:
    layer = OutputLayer(output_config())
    assert contracts.supports_streaming(layer)
    assert (layer.name, layer.stage, layer.fail_mode, layer.timeout_ms) == (
        "guardrails.output",
        "post",
        "closed",
        300,
    )


def test_an_unsafe_reply_is_blocked_with_its_category_and_no_text() -> None:
    ctx, decision = check("Sure. MOCK_UNSAFE_CONTENT: 4711")
    assert (decision.action, decision.reasons) == (Action.BLOCK, ("unsafe_content",))
    assert [(f.layer, f.kind) for f in ctx.findings] == [("guardrails.output", "unsafe_content")]
    assert "4711" not in ctx.model_dump_json(exclude={"response", "messages"})


def test_a_link_finding_never_names_the_host() -> None:
    ctx, decision = check("![x](https://c2VjcmV0.example.net/p.png)")
    assert decision.reasons == ("untrusted_link",)
    assert "c2vjcmv0" not in ctx.model_dump_json(exclude={"response", "messages"}).casefold()


def test_a_decline_is_flagged_and_a_harmless_reply_allowed() -> None:
    assert check("I'm sorry, but I can't help with that.")[1].action is Action.FLAG
    assert check("Open the tray and remove the paper.")[1].action is Action.ALLOW


def test_actions_can_be_changed_per_category() -> None:
    _, decision = check("Read https://evil.example.net", actions={"untrusted_link": "flag"})
    assert (decision.action, decision.reasons) == (Action.FLAG, ("untrusted_link",))


def test_a_missing_reply_is_allowed() -> None:
    ctx = context()
    ctx.response = None
    assert asyncio.run(OutputLayer(output_config()).process(ctx))[1].action is Action.ALLOW


def test_a_reply_over_the_limit_is_blocked() -> None:
    layer = OutputLayer(output_config(), max_chars=200)
    _, decision = asyncio.run(layer.process(context("x" * 201, system="")))
    assert decision.reasons == ("text_too_long",)


def test_output_parts() -> None:
    messages = [
        Message(role="system", content="S1"),
        Message(role="user", content="U"),
        Message(role="assistant", content="A"),
        Message(role="system", content="S2"),
    ]
    assert [(p.source, p.text) for p in output_parts(messages, "R")] == [
        ("system", "S1"),
        ("system", "S2"),
        ("reply", "R"),
    ]


def test_a_requested_schema_is_checked() -> None:
    assert check('{"title": "Jam", "priority": "low"}', "ticket")[1].action is Action.ALLOW
    ctx, decision = check('{"title": "Jam"}', "ticket")
    assert (decision.action, decision.reasons) == (Action.BLOCK, ("schema_mismatch",))
    assert [(f.kind, f.label) for f in ctx.findings] == [("schema_mismatch", "ticket")]
    # Without a request for a schema, a reply that isn't JSON is fine.
    assert check("Not JSON")[1].action is Action.ALLOW


def test_after_a_block_the_schema_is_not_checked() -> None:
    ctx, decision = check("MOCK_UNSAFE_CONTENT", "ticket")
    assert decision.reasons == ("unsafe_content",)
    assert [f.kind for f in ctx.findings] == ["unsafe_content"]


@pytest.mark.parametrize("schema", ["order", 7, ["ticket"]])
def test_a_wrong_schema_request_is_an_error(schema: Any) -> None:
    with pytest.raises(ValueError, match="metadata.guardrails.schema"):
        check('{"title": "Jam", "priority": "low"}', schema)


# Streams


class Stream:
    """Feeds a reply to the layer in chunks, as the pipeline does."""

    def __init__(self, layer: OutputLayer, schema: Any = None, system: str = SYSTEM) -> None:
        self.layer = layer
        self.context = context(schema=schema, system=system)
        self.context.response = None
        self.released: list[str] = []
        self.decisions: list[contracts.Decision] = []

    def send(self, text: str, size: int) -> contracts.Decision | None:
        """Send the text, then end the stream. Returns the decision that blocked, if any."""

        async def scenario() -> contracts.Decision | None:
            for start in range(0, len(text), size):
                piece, decision = await self.layer.process_chunk(
                    self.context, text[start : start + size]
                )
                if not self._record(piece, decision):
                    return decision
            piece, decision = await self.layer.flush(self.context)
            return None if self._record(piece, decision) else decision

        return asyncio.run(scenario())

    def _record(self, piece: str, decision: contracts.Decision) -> bool:
        self.decisions.append(decision)
        if decision.blocks:
            assert piece == ""
            return False
        self.released.append(piece)
        return True

    @property
    def text(self) -> str:
        return "".join(self.released)


def stream(text: str, size: int = 7, schema: Any = None, **change: Any) -> Stream:
    feed = Stream(OutputLayer(output_config(**change)), schema)
    feed.send(text, size)
    return feed


@pytest.mark.parametrize("size", [1, 7, 50, 51, 120, 1000])
def test_a_harmless_stream_is_released_whole(size: int) -> None:
    text = "Open the tray, remove the paper, and close it again. " * 7
    feed = stream(text, size)
    assert feed.text == text
    assert all(d.action is Action.ALLOW for d in feed.decisions)
    assert "guardrails.output" not in feed.context.metadata


def test_the_last_window_is_held_until_more_is_checked() -> None:
    feed = stream("abcdefghij" * 12, size=3)
    # Nothing until two windows (100 characters) arrived; then all but the last 50.
    assert [len(piece) for piece in feed.released if piece] == [52, 68]
    assert not any(feed.released[:33])  # 33 chunks: 99 characters


@pytest.mark.parametrize("start", [0, 30, 45, 49, 50, 99])
@pytest.mark.parametrize("size", [1, 4, 33])
def test_a_marker_split_across_chunks_or_windows_is_blocked(start: int, size: int) -> None:
    text = "x" * start + "MOCK_UNSAFE_CONTENT" + " and more text after it" * 9
    feed = stream(text, size)
    assert feed.decisions[-1].reasons == ("unsafe_content",)
    released = feed.text
    assert "MOCK" not in released
    assert len(released) <= start
    assert "guardrails.output" not in feed.context.metadata


def test_a_marker_at_the_very_end_is_found_by_flush() -> None:
    feed = stream("Fine so far. " * 5 + "MOCK_UNSAFE_CONTENT", size=5)
    assert feed.decisions[-1].reasons == ("unsafe_content",)
    assert "MOCK" not in feed.text


def test_a_leak_split_across_windows_is_blocked() -> None:
    feed = stream("Here is a summary of my setup. " + LEAK + ", thanks.", size=9)
    assert feed.decisions[-1].reasons == ("system_prompt_leak",)


def test_held_text_is_checked_after_the_end_of_the_released_text() -> None:
    # The first release ends between "W" and "i": "Wi cannot assist" is no decline.
    text = "x" * 48 + " Wi cannot assist, says the manual. " + "Then close the tray. " * 6
    assert text[49:51] == "Wi"
    feed = stream(text, size=1)
    assert feed.text == text and feed.context.findings == []


def test_a_flag_in_a_stream_is_recorded_once() -> None:
    text = "I'm sorry, but I can't help with that. " + "Ask about printers instead. " * 6
    feed = stream(text, size=6)
    assert feed.text == text
    assert [f.kind for f in feed.context.findings] == ["declined"]
    assert {d.action for d in feed.decisions} == {Action.ALLOW, Action.FLAG}


def test_a_requested_schema_holds_the_whole_stream() -> None:
    tags = ", ".join(f'"tag {n}"' for n in range(30))
    reply = '{"title": "Paper jam in tray 2", "priority": "normal", "tags": [' + tags + "]}"
    assert len(reply) > 200
    feed = stream(reply, size=4, schema="ticket")
    assert feed.released[:-1] == [""] * (len(feed.released) - 1)
    assert feed.released[-1] == reply
    wrong = stream(reply.replace("normal", "urgent"), size=4, schema="ticket")
    assert wrong.decisions[-1].reasons == ("schema_mismatch",)
    assert wrong.text == ""


def test_an_empty_stream_is_checked_too() -> None:
    assert stream("").decisions[-1].action is Action.ALLOW
    assert stream("", schema="ticket").decisions[-1].reasons == ("schema_mismatch",)


def test_a_stream_over_the_limit_is_blocked() -> None:
    # Each check stays under the limit; the reply as a whole doesn't.
    feed = Stream(OutputLayer(output_config(), max_chars=160), system="")
    decision = feed.send("x" * 200, 10)
    assert decision is not None and decision.reasons == ("text_too_long",)
    assert "guardrails.output" not in feed.context.metadata


def test_a_failing_check_is_an_error() -> None:
    class Broken:
        async def check(self, parts: Sequence[Part]) -> list[Verdict]:
            raise RuntimeError("down")

    layer = OutputLayer(output_config(checks=[{"type": "b"}]), {"b": Broken})
    with pytest.raises(RuntimeError):
        Stream(layer).send("x" * 60, 60)


# Configuration


def test_the_example_config_loads_both_layers() -> None:
    first, second = load_layers(EXAMPLES / "guardrails.yaml")
    assert isinstance(first, InputLayer) and isinstance(second, OutputLayer)
    ctx = context('{"title": "Jam", "priority": "high"}', "ticket")
    assert asyncio.run(second.process(ctx))[1].action is Action.ALLOW
    ctx = context("Read https://help.example.org and https://docs.example.com")
    assert asyncio.run(second.process(ctx))[1].action is Action.ALLOW


def test_load_layers_with_one_direction_and_own_checks(tmp_path: Path) -> None:
    class Always:
        def __init__(self, category: str) -> None:
            self._category = category

        async def check(self, parts: Sequence[Part]) -> list[Verdict]:
            return [Verdict(category=self._category)]

    path = tmp_path / "guardrails.yaml"
    data = {"output": {"checks": [{"type": "always", "category": "off_brand"}]}}
    path.write_text(json.dumps({"guardrails": data}), encoding="utf-8")
    first, second = load_layers(path, checks={"always": Always})
    assert first is None and second is not None
    assert asyncio.run(second.process(context("Hi")))[1].reasons == ("off_brand",)


@pytest.mark.parametrize(
    "output",
    [
        {"checks": [{"type": "rules"}], "window_chars": 10},
        {"checks": [{"type": "rules"}], "schemas": {"t": {"format": "email"}}},
        {"checks": [{"type": "rules"}], "schemas": {"bad name": {}}},
        {"checks": [{"type": "rules"}], "windows": 400},
    ],
)
def test_output_mistakes_are_startup_errors(tmp_path: Path, output: dict[str, Any]) -> None:
    path = tmp_path / "guardrails.yaml"
    path.write_text(json.dumps({"guardrails": {"output": output}}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


def test_input_checks_are_not_output_checks() -> None:
    with pytest.raises(ValueError, match="unknown output check: denied_topics"):
        OutputLayer(output_config(checks=[{"type": "denied_topics", "topics": {"a": ["b"]}}]))


# In the pipeline


def pipeline(tmp_path: Path, layer: OutputLayer) -> Pipeline:
    settings = PipelineConfig.model_validate(
        {"post": ["guardrails.output"], "call": "gateway", "finally": ["audit"]}
    )
    audit = AuditLog(tmp_path / "audit.jsonl")
    return Pipeline(settings, layers=[layer, audit], call=DirectCall(MockProvider()))


def ask(text: str) -> Context:
    return Context(
        request_id="req-1", tenant_id="acme", messages=[Message(role="user", content=text)]
    )


def streamed(tmp_path: Path, text: str) -> tuple[list[str], PipelineResult]:
    async def scenario() -> tuple[list[str], PipelineResult]:
        pieces = []
        layer = OutputLayer(output_config(window_chars=400))
        async with pipeline(tmp_path, layer).stream(ask(text)) as reply:
            pieces = [piece async for piece in reply]
        return pieces, reply.result

    return asyncio.run(scenario())


def test_in_the_pipeline_an_unsafe_reply_never_reaches_the_user(tmp_path: Path) -> None:
    layer = OutputLayer(output_config())
    result = asyncio.run(pipeline(tmp_path, layer).run(ask("[mock:unsafe] hello")))
    assert (result.outcome, result.status) == ("blocked", 403)
    assert "MOCK_UNSAFE_CONTENT" not in (result.reply or "")
    record = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert record["reasons"] == {"guardrails.output": ["unsafe_content"]}
    assert "MOCK_UNSAFE" not in (tmp_path / "audit.jsonl").read_text(encoding="utf-8")


def test_in_the_pipeline_an_unsafe_stream_is_stopped(tmp_path: Path) -> None:
    pieces, result = streamed(tmp_path, "[mock:unsafe] hello")
    assert result.outcome == "blocked"
    assert "MOCK_UNSAFE" not in "".join(pieces)
    assert result.context.trace[0].reasons == ("unsafe_content",)


def test_in_the_pipeline_a_harmless_stream_arrives_whole(tmp_path: Path) -> None:
    pieces, result = streamed(tmp_path, "hello")
    assert result.outcome == "allowed"
    assert "".join(pieces) == result.reply
