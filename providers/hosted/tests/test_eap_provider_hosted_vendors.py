"""Anthropic and Gemini, offline: every request goes to a fake vendor."""

import asyncio
import importlib.util
import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from eap_contracts import (
    Context,
    Message,
    Principal,
    ProviderError,
    StreamChunk,
    StreamingProvider,
    ToolCall,
    ToolSpec,
)
from eap_gateway import load_gateway
from eap_provider_hosted import (
    ANTHROPIC,
    GEMINI,
    AnthropicProvider,
    GeminiProvider,
    HostedProvider,
    load_providers,
)

KEY = "test-key-not-real"
EXAMPLES = Path(__file__).parents[1] / "examples"
ALL_KEYS = {
    "OPENAI_API_KEY": KEY,
    "GROQ_API_KEY": KEY,
    "ANTHROPIC_API_KEY": "ant-" + KEY,
    "GEMINI_API_KEY": "gem-" + KEY,
}
PROMPT = [Message(role="system", content="Be brief."), Message(role="user", content="Secret 4711")]

Handler = Callable[[httpx.Request], httpx.Response]
Answer = httpx.Response | Handler | Exception
Adapter = type[AnthropicProvider] | type[GeminiProvider]


class FakeVendor:
    """Answers every request the same way, and keeps the requests."""

    def __init__(self, answer: Answer) -> None:
        self.answer = answer
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer if isinstance(self.answer, httpx.Response) else self.answer(request)

    def provider(self, adapter: Adapter) -> HostedProvider:
        vendor = ANTHROPIC if adapter is AnthropicProvider else GEMINI
        return adapter(
            vendor,
            KEY,
            name="standard-a",
            model="model-1",
            max_output_tokens=50,
            transport=httpx.MockTransport(self.handle),
        )

    def body(self) -> Any:
        return json.loads(self.requests[0].content)


class Body(httpx.AsyncByteStream):
    """A reply in given pieces, which knows if it was closed."""

    def __init__(self, *parts: bytes, hang: bool = False) -> None:
        self.parts, self.hang = parts, hang
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for part in self.parts:
            yield part
        if self.hang:
            await asyncio.sleep(60)

    async def aclose(self) -> None:
        self.closed = True


async def collect(stream: AsyncGenerator[StreamChunk, None]) -> list[StreamChunk]:
    return [chunk async for chunk in stream]


def text_of(chunks: list[StreamChunk]) -> str:
    return "".join(chunk.text for chunk in chunks)


def last_usage(chunks: list[StreamChunk]) -> tuple[int, int]:
    usage = [chunk.usage for chunk in chunks if chunk.usage][-1]
    return usage.input_tokens, usage.output_tokens


def failing(call: Callable[[], object]) -> str:
    with pytest.raises(ProviderError) as error:
        call()
    assert str(error.value) == error.value.kind  # nothing from the vendor
    return error.value.kind


def complete(adapter: Adapter, answer: Answer, messages: list[Message] = PROMPT) -> Any:
    return asyncio.run(FakeVendor(answer).provider(adapter).complete(messages))


def stream(adapter: Adapter, answer: Answer) -> list[StreamChunk]:
    return asyncio.run(collect(FakeVendor(answer).provider(adapter).stream(PROMPT)))


def seen_before_error(adapter: Adapter, raw: bytes) -> tuple[str, list[StreamChunk]]:
    seen: list[StreamChunk] = []

    async def run() -> None:
        provider = FakeVendor(httpx.Response(200, content=raw)).provider(adapter)
        async for chunk in provider.stream(PROMPT):
            seen.append(chunk)

    return failing(lambda: asyncio.run(run())), seen


@pytest.mark.parametrize("adapter", [AnthropicProvider, GeminiProvider])
def test_follows_the_provider_interface(adapter: Adapter) -> None:
    assert isinstance(FakeVendor(httpx.Response(200)).provider(adapter), StreamingProvider)


STATUSES = [(400, "invalid"), (401, "auth"), (402, "rate_limited"), (403, "auth")]
STATUSES += [(404, "unavailable"), (429, "rate_limited"), (500, "unavailable")]
STATUSES += [(503, "unavailable"), (529, "unavailable"), (307, "unavailable")]


@pytest.mark.parametrize("adapter", [AnthropicProvider, GeminiProvider])
@pytest.mark.parametrize(("status", "kind"), STATUSES)
def test_statuses(adapter: Adapter, status: int, kind: str) -> None:
    error = {"error": {"message": f"Secret 4711 {KEY}", "type": "overloaded_error"}}
    for call in (complete, stream):
        vendor = FakeVendor(httpx.Response(status, json=error, headers={"location": "/x"}))
        assert failing(lambda: call(adapter, vendor.handle)) == kind  # noqa: B023
        assert len(vendor.requests) == 1  # no retry, and no redirect


CALL = ToolCall(id="call-1", name="tickets.search")
WITH_TOOLS = [
    ([Message(role="user", content="x"), Message(role="tool", content="y", tool_call_id="c")], ()),
    ([Message(role="assistant", content="", tool_calls=(CALL,))], ()),
    ([Message(role="user", content="x")], (ToolSpec(name="tickets.search"),)),
]


@pytest.mark.parametrize("adapter", [AnthropicProvider, GeminiProvider])
@pytest.mark.parametrize(("messages", "tools"), WITH_TOOLS)
def test_tools_are_refused_before_sending(
    adapter: Adapter, messages: list[Message], tools: tuple[ToolSpec]
) -> None:
    vendor = FakeVendor(httpx.Response(200))
    run_whole = vendor.provider(adapter).complete(messages, tools)
    assert failing(lambda: asyncio.run(run_whole)) == "invalid"
    run = vendor.provider(adapter).stream(messages, tools)
    assert failing(lambda: asyncio.run(collect(run))) == "invalid"
    assert vendor.requests == []


@pytest.mark.parametrize("adapter", [AnthropicProvider, GeminiProvider])
def test_closing_the_stream_closes_the_connection(adapter: Adapter) -> None:
    first = anthropic_sse(START, text("Hi")) if adapter is AnthropicProvider else gemini_sse("Hi")
    body = Body(first, hang=True)

    async def run() -> None:
        stream = FakeVendor(httpx.Response(200, stream=body)).provider(adapter).stream(PROMPT)
        async for chunk in stream:
            if chunk.text:
                break
        await stream.aclose()

    asyncio.run(run())
    assert body.closed


# Anthropic


def message(*blocks: dict[str, Any], reason: str | None = "end_turn") -> dict[str, Any]:
    usage = {"input_tokens": 7, "output_tokens": 3}
    usage |= {"cache_creation_input_tokens": 2, "cache_read_input_tokens": 1}
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "model-1",
        "content": list(blocks),
        "stop_reason": reason,
        "stop_sequence": None,
        "usage": usage,
    }


HI = {"type": "text", "text": "Hi"}
THINKING = {"type": "thinking", "thinking": "", "signature": "abc"}


def anthropic_sse(*events: dict[str, Any]) -> bytes:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


START = {"type": "message_start", "message": message(reason=None) | {"usage": {"input_tokens": 7}}}
STOP = {"type": "message_stop"}


def text(value: str, kind: str = "text_delta") -> dict[str, Any]:
    field = "thinking" if kind == "thinking_delta" else "text"
    return {"type": "content_block_delta", "index": 0, "delta": {"type": kind, field: value}}


def ending(reason: str | None = "end_turn", output: int = 3) -> dict[str, Any]:
    delta = {"stop_reason": reason, "stop_sequence": None}
    return {"type": "message_delta", "delta": delta, "usage": {"output_tokens": output}}


REPLY: list[dict[str, Any]] = [
    START,
    {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking"}},
    text("plan", "thinking_delta"),
    {"type": "content_block_stop", "index": 0},
    {"type": "ping"},
    {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
    text("Hi "),
    text("there"),
    {"type": "content_block_stop", "index": 1},
    ending(),
    STOP,
]


def test_anthropic_request() -> None:
    vendor = FakeVendor(httpx.Response(200, json=message(HI)))
    asyncio.run(vendor.provider(AnthropicProvider).complete(PROMPT))
    (request,) = vendor.requests
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["anthropic-version"] == "2026-10-21"
    assert "x-api-key" not in request.headers
    assert vendor.body() == {
        "model": "model-1",
        "max_tokens": 50,
        "system": "Be brief.",
        "messages": [{"role": "user", "content": "Secret 4711"}],
    }


def test_anthropic_system_messages() -> None:
    vendor = FakeVendor(httpx.Response(200, json=message(HI)))
    later = [
        Message(role="system", content="One."),
        Message(role="system", content="Two."),
        Message(role="user", content="Hi"),
        Message(role="system", content="Later."),
    ]
    asyncio.run(vendor.provider(AnthropicProvider).complete(later))
    asyncio.run(vendor.provider(AnthropicProvider).complete(PROMPT[1:]))
    first, second = (json.loads(request.content) for request in vendor.requests)
    assert first["system"] == "One.\n\nTwo."
    assert [turn["role"] for turn in first["messages"]] == ["user", "system"]
    assert "system" not in second


def test_anthropic_streamed_request() -> None:
    vendor = FakeVendor(httpx.Response(200, content=anthropic_sse(*REPLY)))
    asyncio.run(collect(vendor.provider(AnthropicProvider).stream(PROMPT)))
    assert vendor.body()["stream"] is True and vendor.body()["max_tokens"] == 50


def test_anthropic_whole_reply() -> None:
    other = {"type": "a_new_block", "text": "hidden"}
    reply = complete(AnthropicProvider, httpx.Response(200, json=message(THINKING, HI, other, HI)))
    assert (reply.text, reply.finish_reason) == ("HiHi", "stop")
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (10, 3)  # 7 + 2 + 1 cached
    assert (reply.usage.provider, reply.usage.model) == ("standard-a", "model-1")


@pytest.mark.parametrize(
    ("reason", "finish"),
    [
        ("end_turn", "stop"),
        ("stop_sequence", "stop"),
        ("max_tokens", "length"),
        ("model_context_window_exceeded", "length"),
    ],
)
def test_anthropic_endings(reason: str, finish: str) -> None:
    reply = complete(AnthropicProvider, httpx.Response(200, json=message(reason=reason)))
    assert (reply.text, reply.finish_reason) == ("", finish)
    chunks = stream(
        AnthropicProvider, httpx.Response(200, content=anthropic_sse(START, ending(reason), STOP))
    )
    assert chunks[-1].finish_reason == finish


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        (message(HI, reason="refusal") | {"stop_details": {"type": "refusal"}}, "refused"),
        (message(reason="tool_use"), "invalid"),
        (message(reason="pause_turn"), "invalid"),
        (message(reason="a-new-reason"), "invalid"),
        (message(reason=None), "invalid"),
        (
            {"type": "error", "error": {"type": "overloaded_error", "message": "Secret 4711"}},
            "unavailable",
        ),
        (message(HI) | {"usage": {"input_tokens": -1}}, "unavailable"),
        (message(HI) | {"content": None}, "unavailable"),
        ([], "unavailable"),
    ],
)
def test_anthropic_replies_that_are_not_a_normal_reply(body: Any, kind: str) -> None:
    assert failing(lambda: complete(AnthropicProvider, httpx.Response(200, json=body))) == kind


def test_anthropic_stream() -> None:
    chunks = stream(AnthropicProvider, httpx.Response(200, content=anthropic_sse(*REPLY)))
    assert text_of(chunks) == "Hi there"
    assert [c.finish_reason for c in chunks if c.finish_reason] == ["stop"]
    assert chunks[-1].finish_reason == "stop"
    assert last_usage(chunks) == (7, 3)
    first = chunks[0]
    assert first.usage is not None and (first.usage.provider, first.usage.model) == (
        "standard-a",
        "model-1",
    )
    assert chunks[1].usage is not None and chunks[1].usage.input_tokens == 7  # before any text


def test_anthropic_stream_counts_are_totals_so_far() -> None:
    raw = anthropic_sse(START, text("Hi"), ending(None, 2), ending("end_turn", 5), STOP)
    chunks = stream(AnthropicProvider, httpx.Response(200, content=raw))
    assert last_usage(chunks) == (7, 5) and chunks[-1].finish_reason == "stop"
    more = ending() | {
        "usage": {"output_tokens": 4, "input_tokens": 9, "cache_read_input_tokens": 1}
    }
    chunks = stream(
        AnthropicProvider, httpx.Response(200, content=anthropic_sse(START, more, STOP))
    )
    assert last_usage(chunks) == (10, 4)


def test_anthropic_unknown_events_are_skipped() -> None:
    odd = [
        {"type": "a_new_event", "data": [1]},
        text("x", "a_new_delta"),
        text("y", "citations_delta"),
    ]
    raw = anthropic_sse(START, *odd, text("Hi"), ending(), STOP)
    assert text_of(stream(AnthropicProvider, httpx.Response(200, content=raw))) == "Hi"


def test_anthropic_refusal_partway_through_a_stream() -> None:
    raw = anthropic_sse(START, text("Hi"), ending("refusal", 9), STOP)
    kind, seen = seen_before_error(AnthropicProvider, raw)
    assert kind == "refused" and text_of(seen) == "Hi"
    assert last_usage(seen) == (7, 9)  # the tokens of a refusal are billed, so they are kept


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        ({"type": "overloaded_error", "message": "Secret 4711"}, "unavailable"),
        ({"type": "api_error"}, "unavailable"),
        ({"type": "timeout_error"}, "unavailable"),
        ({"type": "rate_limit_error"}, "rate_limited"),
        ({"type": "billing_error"}, "rate_limited"),
        ({"type": "invalid_request_error"}, "invalid"),
        ({"type": "a_new_error"}, "invalid"),
        ({"message": "x"}, "invalid"),
        ("overloaded_error", "invalid"),
    ],
)
def test_anthropic_errors_inside_a_stream(error: Any, kind: str) -> None:
    raw = anthropic_sse(START, text("Hi"), {"type": "error", "error": error}, ending(), STOP)
    found, seen = seen_before_error(AnthropicProvider, raw)
    assert (found, text_of(seen)) == (kind, "Hi")


@pytest.mark.parametrize("reason", ["tool_use", "pause_turn", "a-new-reason"])
def test_anthropic_unknown_endings_in_a_stream(reason: str) -> None:
    raw = anthropic_sse(START, text("Hi"), ending(reason), STOP)
    assert seen_before_error(AnthropicProvider, raw)[0] == "invalid"


BROKEN = {
    "nothing": b"",
    "no stop event": anthropic_sse(*REPLY[:-1]),
    "stop without a reason": anthropic_sse(START, text("Hi"), STOP),
    "only a reason": anthropic_sse(START, ending()),
    "not JSON": b"event: x\ndata: {oops\n\n" + anthropic_sse(*REPLY),
    "no type": b'data: {"delta": {}}\n\n' + anthropic_sse(*REPLY),
    "text that is not text": anthropic_sse(
        START, text("Hi") | {"delta": {"type": "text_delta", "text": 5}}
    ),
}


@pytest.mark.parametrize("raw", BROKEN.values(), ids=BROKEN.keys())
def test_anthropic_stream_that_breaks_off_is_not_a_reply(raw: bytes) -> None:
    assert (
        failing(lambda: stream(AnthropicProvider, httpx.Response(200, content=raw)))
        == "unavailable"
    )


# Gemini


def candidate(*parts: dict[str, Any], reason: str | None = "STOP") -> dict[str, Any]:
    found: dict[str, Any] = {"content": {"role": "model", "parts": list(parts)}, "index": 0}
    return found | ({"finishReason": reason} if reason else {})


def part(value: str, thought: bool = False) -> dict[str, Any]:
    return {"text": value, "thought": True} if thought else {"text": value}


USAGE = {
    "promptTokenCount": 7,
    "toolUsePromptTokenCount": 1,
    "candidatesTokenCount": 3,
    "thoughtsTokenCount": 4,
    "cachedContentTokenCount": 2,
    "totalTokenCount": 15,
}


def generated(*candidates: dict[str, Any], usage: dict[str, Any] | None = USAGE) -> dict[str, Any]:
    reply: dict[str, Any] = {"candidates": list(candidates), "modelVersion": "model-1"}
    return reply | ({"usageMetadata": usage} if usage else {})


def gemini_sse(*texts: str, reason: str = "STOP") -> bytes:
    chunks = [
        generated(candidate(part(t), reason=None), usage={"promptTokenCount": 7}) for t in texts
    ]
    chunks.append(generated(candidate(reason=reason)))
    return b"".join(b"data: " + json.dumps(chunk).encode() + b"\r\n\r\n" for chunk in chunks)


def raw_gemini(*chunks: Any) -> bytes:
    return b"".join(b"data: " + json.dumps(chunk).encode() + b"\n\n" for chunk in chunks)


def test_gemini_request() -> None:
    vendor = FakeVendor(httpx.Response(200, json=generated(candidate(part("Hi")))))
    asyncio.run(vendor.provider(GeminiProvider).complete(PROMPT))
    (request,) = vendor.requests
    url = "https://generativelanguage.googleapis.com/v1beta/models/model-1:generateContent"
    assert str(request.url) == url
    assert request.headers["x-goog-api-key"] == KEY and "authorization" not in request.headers
    assert vendor.body() == {
        "contents": [{"role": "user", "parts": [{"text": "Secret 4711"}]}],
        "generationConfig": {"maxOutputTokens": 50},
        "systemInstruction": {"parts": [{"text": "Be brief."}]},
    }


def test_gemini_roles() -> None:
    vendor = FakeVendor(httpx.Response(200, json=generated(candidate(part("Hi")))))
    turns = [Message(role="user", content="a"), Message(role="assistant", content="b")]
    asyncio.run(vendor.provider(GeminiProvider).complete(turns))
    assert [turn["role"] for turn in vendor.body()["contents"]] == ["user", "model"]
    assert "systemInstruction" not in vendor.body()
    later = [*turns, Message(role="system", content="Later.")]
    assert (
        failing(lambda: asyncio.run(vendor.provider(GeminiProvider).complete(later))) == "invalid"
    )
    assert len(vendor.requests) == 1


def test_gemini_streamed_request() -> None:
    vendor = FakeVendor(httpx.Response(200, content=gemini_sse("Hi")))
    asyncio.run(collect(vendor.provider(GeminiProvider).stream(PROMPT)))
    url = "https://generativelanguage.googleapis.com/v1beta/models/model-1:streamGenerateContent?alt=sse"
    assert str(vendor.requests[0].url) == url
    assert "stream" not in vendor.body()


@pytest.mark.parametrize(
    "model", ["", "../files", "a/b", "m?key=x", "m#x", "Model", "m:x", " m", "-m"]
)
def test_gemini_model_cannot_change_the_address(model: str) -> None:
    with pytest.raises(ValueError, match="Gemini model"):
        GeminiProvider(GEMINI, KEY, name="a", model=model, max_output_tokens=1)


def test_gemini_whole_reply() -> None:
    body = generated(
        candidate(part("plan", thought=True), part("Hi"), part(" there")), candidate(part("other"))
    )
    reply = complete(GeminiProvider, httpx.Response(200, json=body))
    assert (reply.text, reply.finish_reason) == ("Hi there", "stop")
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (8, 7)  # thinking is output
    assert (reply.usage.provider, reply.usage.model) == ("standard-a", "model-1")
    empty = complete(GeminiProvider, httpx.Response(200, json=generated(candidate(), usage=None)))
    assert (empty.text, empty.usage.output_tokens) == ("", 0)


@pytest.mark.parametrize(
    ("reason", "finish"), [("STOP", "stop"), ("MAX_TOKENS", "length"), ("CONTINUATION", "length")]
)
def test_gemini_endings(reason: str, finish: str) -> None:
    body = generated(candidate(part("Hi"), reason=reason))
    assert complete(GeminiProvider, httpx.Response(200, json=body)).finish_reason == finish
    chunks = stream(GeminiProvider, httpx.Response(200, content=gemini_sse("Hi", reason=reason)))
    assert chunks[-1].finish_reason == finish


REFUSED = ["SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY"]
REFUSED += ["IMAGE_PROHIBITED_CONTENT", "IMAGE_RECITATION", "ESCALATION", "PUP_LIMITED_DISABLED"]
INVALID = [
    "OTHER",
    "LANGUAGE",
    "MALFORMED_FUNCTION_CALL",
    "UNEXPECTED_TOOL_CALL",
    "MALFORMED_RESPONSE",
]
INVALID += ["FINISH_REASON_UNSPECIFIED", "A_NEW_REASON"]
BLOCKED = {"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": USAGE}


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        *[(generated(candidate(part("bad"), reason=r)), "refused") for r in REFUSED],
        *[(generated(candidate(part("x"), reason=r)), "invalid") for r in INVALID],
        (BLOCKED, "refused"),
        (BLOCKED | {"promptFeedback": {"blockReason": "OTHER"}}, "refused"),
        (generated(), "invalid"),
        (generated(candidate(part("Hi"), reason=None)), "invalid"),
        (
            {"error": {"code": 503, "status": "UNAVAILABLE", "message": "Secret 4711"}},
            "unavailable",
        ),
        ({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}, "rate_limited"),
        ({"error": {"code": 400, "status": "INVALID_ARGUMENT"}}, "invalid"),
        ({"error": "x"}, "invalid"),
        (generated(candidate(part("Hi")), usage={"promptTokenCount": -1}), "unavailable"),
        (generated(candidate({"text": 5})), "unavailable"),
        ([], "unavailable"),
    ],
)
def test_gemini_replies_that_are_not_a_normal_reply(body: Any, kind: str) -> None:
    assert failing(lambda: complete(GeminiProvider, httpx.Response(200, json=body))) == kind


def test_gemini_stream() -> None:
    chunks = stream(GeminiProvider, httpx.Response(200, content=gemini_sse("Hi ", "there")))
    assert text_of(chunks) == "Hi there"
    assert [c.finish_reason for c in chunks if c.finish_reason] == ["stop"]
    assert chunks[-1].finish_reason == "stop"
    assert last_usage(chunks) == (8, 7)
    first = chunks[0]
    assert first.usage is not None and (first.usage.provider, first.usage.model) == (
        "standard-a",
        "model-1",
    )


def test_gemini_stream_counts_tokens_from_the_start() -> None:
    chunks = stream(GeminiProvider, httpx.Response(200, content=gemini_sse("Hi ", "there")))
    first_text = next(i for i, chunk in enumerate(chunks) if chunk.text)
    usage = chunks[first_text + 1].usage
    assert usage is not None and usage.input_tokens == 7  # before the stream ends


def test_gemini_stream_skips_thinking() -> None:
    raw = raw_gemini(
        generated(candidate(part("plan", thought=True), reason=None)),
        generated(candidate(part("Hi"))),
    )
    assert text_of(stream(GeminiProvider, httpx.Response(200, content=raw))) == "Hi"


@pytest.mark.parametrize(
    ("chunk", "kind"),
    [
        (generated(candidate(part("bad"), reason="SAFETY")), "refused"),
        (generated(candidate(reason="OTHER")), "invalid"),
        (BLOCKED, "refused"),
        ({"error": {"code": 500, "status": "INTERNAL", "message": "Secret 4711"}}, "unavailable"),
        ({"error": {"code": 504, "status": "DEADLINE_EXCEEDED"}}, "unavailable"),
        ({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}, "rate_limited"),
        ({"error": {"code": 400, "status": "A_NEW_STATUS"}}, "invalid"),
    ],
)
def test_gemini_refusals_and_errors_inside_a_stream(chunk: Any, kind: str) -> None:
    raw = raw_gemini(
        generated(candidate(part("Hi"), reason=None)), chunk, generated(candidate(part("x")))
    )
    found, seen = seen_before_error(GeminiProvider, raw)
    assert (found, text_of(seen)) == (kind, "Hi")


GEMINI_BROKEN = {
    "nothing": b"",
    "no finish reason": raw_gemini(generated(candidate(part("Hi"), reason=None))),
    "not JSON": b"data: {oops\n\n" + gemini_sse("Hi"),
    "unfinished last event": gemini_sse("Hi").removesuffix(b"\r\n\r\n"),
}


@pytest.mark.parametrize("raw", GEMINI_BROKEN.values(), ids=GEMINI_BROKEN.keys())
def test_gemini_stream_that_breaks_off_is_not_a_reply(raw: bytes) -> None:
    assert (
        failing(lambda: stream(GeminiProvider, httpx.Response(200, content=raw))) == "unavailable"
    )


def test_gemini_key_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    complete(GeminiProvider, httpx.Response(200, json=generated(candidate(part("Reply 4711")))))
    failing(
        lambda: complete(
            GeminiProvider, httpx.Response(400, json={"error": {"message": "Secret 4711"}})
        )
    )
    stream(GeminiProvider, httpx.Response(200, content=gemini_sse("Reply 4711")))
    assert KEY not in caplog.text and "4711" not in caplog.text


# Configuration and the gateway


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "providers.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_each_new_kind_uses_its_own_address_key_and_adapter(tmp_path: Path) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.anthropic.com":
            return httpx.Response(200, json=message(HI))
        return httpx.Response(200, json=generated(candidate(part("Hi"))))

    vendor = FakeVendor(answer)
    text = "providers:\n  a: { kind: anthropic, model: m, max_output_tokens: 10 }\n"
    text += "  g: { kind: gemini, model: m, max_output_tokens: 20 }\n"
    providers = load_providers(write(tmp_path, text), ALL_KEYS, httpx.MockTransport(vendor.handle))
    assert isinstance(providers["a"], AnthropicProvider) and isinstance(
        providers["g"], GeminiProvider
    )
    for provider in providers.values():
        assert asyncio.run(provider.complete(PROMPT)).text == "Hi"
    anthropic, gemini = vendor.requests
    assert anthropic.headers["authorization"] == f"Bearer ant-{KEY}"
    assert json.loads(anthropic.content)["max_tokens"] == 10
    assert gemini.headers["x-goog-api-key"] == f"gem-{KEY}"
    assert json.loads(gemini.content)["generationConfig"] == {"maxOutputTokens": 20}


def test_a_bad_gemini_model_is_a_startup_error(tmp_path: Path) -> None:
    text = "providers:\n  g: { kind: gemini, model: '../x', max_output_tokens: 20 }\n"
    with pytest.raises(ValueError, match="Gemini model"):
        load_providers(write(tmp_path, text), ALL_KEYS)


def test_the_example_needs_every_key_unless_told_to_skip() -> None:
    assert len(load_providers(EXAMPLES / "providers.yaml", ALL_KEYS)) == 6
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        load_providers(EXAMPLES / "providers.yaml", ALL_KEYS | {"GEMINI_API_KEY": ""})
    some = load_providers(
        EXAMPLES / "providers.yaml", {"GROQ_API_KEY": KEY}, skip_missing_keys=True
    )
    assert list(some) == ["groq-light"]
    with pytest.raises(ValueError):
        load_gateway(EXAMPLES / "gateway.yaml", some)  # a service can't run with targets missing


def context() -> Context:
    return Context(request_id="r", tenant_id="acme", principal=Principal(id="app"), messages=PROMPT)


def standard_route(anthropic: httpx.Response) -> FakeVendor:
    openai = {"choices": [{"message": {"content": "from openai"}, "finish_reason": "stop"}]}

    def answer(request: httpx.Request) -> httpx.Response:
        return (
            anthropic
            if request.url.host == "api.anthropic.com"
            else httpx.Response(200, json=openai)
        )

    return FakeVendor(answer)


def test_an_anthropic_outage_moves_to_the_next_vendor() -> None:
    vendor = standard_route(httpx.Response(529))
    providers = load_providers(
        EXAMPLES / "providers.yaml", ALL_KEYS, httpx.MockTransport(vendor.handle)
    )
    gateway = load_gateway(EXAMPLES / "gateway.yaml", providers)[1]
    asked = context().model_copy(update={"metadata": {"gateway": {"route": "chat-standard"}}})
    reply = asyncio.run(gateway.call(asked))
    assert (reply.text, reply.usage.provider, reply.usage.attempts) == (
        "from openai",
        "openai-standard",
        2,
    )


def test_an_anthropic_refusal_never_moves_to_the_next_vendor() -> None:
    vendor = standard_route(httpx.Response(200, json=message(reason="refusal")))
    providers = load_providers(
        EXAMPLES / "providers.yaml", ALL_KEYS, httpx.MockTransport(vendor.handle)
    )
    gateway = load_gateway(EXAMPLES / "gateway.yaml", providers)[1]
    asked = context().model_copy(update={"metadata": {"gateway": {"route": "chat-standard"}}})
    assert failing(lambda: asyncio.run(gateway.call(asked))) == "refused"
    assert len(vendor.requests) == 1


# The live check, here against fake vendors


def live_check(monkeypatch: pytest.MonkeyPatch, answer: Answer, keys: dict[str, str]) -> Any:
    spec = importlib.util.spec_from_file_location("live", EXAMPLES / "live.py")
    assert spec is not None and spec.loader is not None
    live = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(live)
    transport = httpx.MockTransport(FakeVendor(answer).handle)

    def fake(path: Path, *, skip_missing_keys: bool) -> dict[str, HostedProvider]:
        return load_providers(path, keys, transport, skip_missing_keys=skip_missing_keys)

    monkeypatch.setattr(live, "load_providers", fake)
    return asyncio.run(live.main())


def test_the_live_check_prints_no_prompt_or_reply(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    keys = {"ANTHROPIC_API_KEY": KEY}
    reply = httpx.Response(200, json=message({"type": "text", "text": "Blue 4711"}))
    assert live_check(monkeypatch, reply, keys) == 1  # the stream gets a whole reply: broken
    printed = capsys.readouterr().out
    assert "anthropic-standard (claude-sonnet-5-5):" in printed
    assert "whole:    ok, text, stop, 10 in, 3 out" in printed
    assert "streamed: failed, unavailable" in printed and "1 provider" not in printed
    assert "4711" not in printed and "sky" not in printed and KEY not in printed


def test_the_live_check_passes_and_needs_a_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if json.loads(request.content).get("stream"):
            return httpx.Response(200, content=anthropic_sse(*REPLY))
        return httpx.Response(200, json=message(HI))

    assert live_check(monkeypatch, answer, {"ANTHROPIC_API_KEY": KEY}) == 0
    assert "2 of 2 providers passed." in capsys.readouterr().out
    assert live_check(monkeypatch, answer, {}) == 2


@pytest.mark.parametrize("adapter", [AnthropicProvider, GeminiProvider])
def test_every_piece_of_a_stream_carries_something(adapter: Adapter) -> None:
    if adapter is AnthropicProvider:
        raw = anthropic_sse(START, text(""), text("Hi"), ending(), STOP)
    else:
        raw = raw_gemini(
            generated(candidate(part(""), reason=None), usage=None),
            generated(candidate(part("Hi"))),
        )
    chunks = stream(adapter, httpx.Response(200, content=raw))
    assert all(c.text or c.usage or c.finish_reason for c in chunks)


def test_gemini_stream_uses_the_first_candidate_only() -> None:
    two = generated(candidate(part("Hi"), reason=None), candidate(part("other"), reason="SAFETY"))
    raw = raw_gemini(two, generated(candidate(reason="STOP")))
    assert text_of(stream(GeminiProvider, httpx.Response(200, content=raw))) == "Hi"
