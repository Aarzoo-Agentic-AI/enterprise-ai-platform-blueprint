"""Offline: every request goes to a fake vendor."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from eap_contracts import (
    Completion,
    Context,
    Message,
    Principal,
    ProviderError,
    StreamChunk,
    StreamingProvider,
    ToolCall,
    ToolSpec,
)
from eap_gateway import Gateway, load_gateway
from eap_provider_hosted import GROQ, OPENAI, OpenAIChatProvider, Vendor, load_providers
from eap_provider_hosted import http as hosted_http
from eap_provider_hosted.http import kind_of

KEY = "test-key-not-real"
EXAMPLES = Path(__file__).parents[1] / "examples"
KEYS = {"OPENAI_API_KEY": KEY, "GROQ_API_KEY": "groq-" + KEY}
ALL_KEYS = KEYS | {"ANTHROPIC_API_KEY": KEY, "GEMINI_API_KEY": KEY}
PROMPT = [Message(role="system", content="Be brief."), Message(role="user", content="Secret 4711")]

Handler = Callable[[httpx.Request], httpx.Response]
Answer = httpx.Response | Handler | Exception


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

    def provider(self, vendor: Vendor = OPENAI) -> OpenAIChatProvider:
        return OpenAIChatProvider(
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

    def __init__(self, *parts: bytes, then: Exception | None = None, hang: bool = False) -> None:
        self.parts, self.then, self.hang = parts, then, hang
        self.read = 0
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for part in self.parts:
            self.read += 1
            yield part
        if self.hang:
            await asyncio.sleep(60)
        if self.then:
            raise self.then

    async def aclose(self) -> None:
        self.closed = True


def whole(text: str | None = "Hi", reason: str = "stop", **message: Any) -> dict[str, Any]:
    choice = {"index": 0, "message": {"role": "assistant", "content": text, **message}}
    return {
        "id": "x",
        "choices": [{**choice, "finish_reason": reason, "logprobs": None}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
    }


def piece(reason: str | None = None, **delta: Any) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": reason}], "usage": None}


TOKENS = {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}
REPLY = [
    piece(role="assistant", content=""),
    piece(content="Hi "),
    piece(content="there"),
    piece("stop"),
    TOKENS,
]


def sse(*chunks: Any, done: bool = True) -> bytes:
    events = [json.dumps(chunk) for chunk in chunks] + ["[DONE]"] * done
    return "".join(f"data: {event}\n\n" for event in events).encode()


def complete(answer: Answer) -> Completion:
    return asyncio.run(FakeVendor(answer).provider().complete(PROMPT))


async def collect(stream: AsyncGenerator[StreamChunk, None]) -> list[StreamChunk]:
    return [chunk async for chunk in stream]


def stream(answer: Answer) -> list[StreamChunk]:
    return asyncio.run(collect(FakeVendor(answer).provider().stream(PROMPT)))


def stream_of(body: bytes | Body) -> list[StreamChunk]:
    if isinstance(body, Body):
        return stream(httpx.Response(200, stream=body))
    return stream(httpx.Response(200, content=body))


def text_of(chunks: list[StreamChunk]) -> str:
    return "".join(chunk.text for chunk in chunks)


def failing(call: Callable[[], object]) -> str:
    with pytest.raises(ProviderError) as error:
        call()
    assert str(error.value) == error.value.kind  # nothing from the vendor
    return error.value.kind


# What is sent


def test_follows_the_provider_interface() -> None:
    assert isinstance(FakeVendor(httpx.Response(200)).provider(), StreamingProvider)


def test_openai_request() -> None:
    vendor = FakeVendor(httpx.Response(200, json=whole()))
    asyncio.run(vendor.provider().complete(PROMPT))
    (request,) = vendor.requests
    assert request.method == "POST"
    assert str(request.url) == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert request.headers["content-type"] == "application/json"
    assert vendor.body() == {
        "model": "model-1",
        "messages": [
            {"role": "system", "content": "Be brief."},
            {"role": "user", "content": "Secret 4711"},
        ],
        "max_completion_tokens": 50,
        "store": False,
    }


def test_groq_request_has_its_own_address_and_no_store() -> None:
    vendor = FakeVendor(httpx.Response(200, json=whole()))
    asyncio.run(vendor.provider(GROQ).complete(PROMPT))
    assert str(vendor.requests[0].url) == "https://api.groq.com/openai/v1/chat/completions"
    assert set(vendor.body()) == {"model", "messages", "max_completion_tokens"}


def test_streamed_request_asks_for_usage() -> None:
    vendor = FakeVendor(httpx.Response(200, content=sse(*REPLY)))
    asyncio.run(collect(vendor.provider().stream(PROMPT)))
    body = vendor.body()
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
    assert body["store"] is False and body["max_completion_tokens"] == 50


def test_any_text_can_be_sent() -> None:
    vendor = FakeVendor(httpx.Response(200, json=whole()))
    odd = "\ud800 \u2028 \x00 é"
    asyncio.run(vendor.provider().complete([Message.model_construct(role="user", content=odd)]))
    assert vendor.body()["messages"][0]["content"] == odd


CALL = ToolCall(id="call-1", name="tickets.search")
WITH_TOOLS = [
    ([Message(role="tool", content="x", tool_call_id="call-1")], ()),
    ([Message(role="assistant", content="", tool_calls=(CALL,))], ()),
    ([Message(role="user", content="x")], (ToolSpec(name="tickets.search"),)),
]


@pytest.mark.parametrize(("messages", "tools"), WITH_TOOLS)
def test_tools_are_refused_before_sending(messages: list[Message], tools: tuple[ToolSpec]) -> None:
    # Tool calls aren't supported by the hosted adapters yet.
    vendor = FakeVendor(httpx.Response(200, json=whole()))
    assert failing(lambda: asyncio.run(vendor.provider().complete(messages, tools))) == "invalid"
    run = vendor.provider().stream(messages, tools)
    assert failing(lambda: asyncio.run(collect(run))) == "invalid"
    assert vendor.requests == []


# Whole replies


def test_whole_reply() -> None:
    reply = complete(httpx.Response(200, json=whole()))
    assert (reply.text, reply.finish_reason) == ("Hi", "stop")
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (7, 3)
    assert (reply.usage.provider, reply.usage.model) == ("standard-a", "model-1")


def test_a_cut_off_reply_is_marked_even_when_empty() -> None:
    assert complete(httpx.Response(200, json=whole("Hi", "length"))).finish_reason == "length"
    reply = complete(httpx.Response(200, json=whole(None, "length")))
    assert (reply.text, reply.finish_reason) == ("", "length")


def test_a_reply_without_usage_counts_none() -> None:
    body = whole() | {"usage": None}
    assert complete(httpx.Response(200, json=body)).usage.output_tokens == 0


def test_reasoning_and_other_extra_fields_are_not_part_of_the_reply() -> None:
    assert complete(httpx.Response(200, json=whole("Hi", reasoning="secret plan"))).text == "Hi"


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        (whole(None, "stop", refusal="No."), "refused"),
        (whole("Part", "content_filter"), "refused"),
        (whole(None, "tool_calls"), "invalid"),
        (whole("x", "a-new-reason"), "invalid"),
        (whole() | {"choices": []}, "unavailable"),
        ({"error": {"message": "Secret 4711"}}, "unavailable"),
        (whole() | {"usage": {"prompt_tokens": -1}}, "unavailable"),
        ([], "unavailable"),
    ],
)
def test_replies_that_are_not_a_normal_reply(body: Any, kind: str) -> None:
    assert failing(lambda: complete(httpx.Response(200, json=body))) == kind


@pytest.mark.parametrize("content", [b"", b"<html>", b'{"choices": [', b"\xff\xfe"])
def test_replies_that_are_not_json(content: bytes) -> None:
    assert failing(lambda: complete(httpx.Response(200, content=content))) == "unavailable"


def test_a_reply_without_end(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hosted_http, "MAX_REPLY_BYTES", 1000)
    body = Body(*[b" " * 100] * 50)
    assert failing(lambda: complete(httpx.Response(200, stream=body))) == "unavailable"
    assert body.read < 15 and body.closed


# Errors


STATUSES = {
    "auth": [401, 403],
    "rate_limited": [402, 429],
    "invalid": [400, 408, 409, 413, 415, 422, 424, 451, 497, 499],
    "unavailable": [201, 204, 206, 301, 302, 307, 308, 404, 498, 500, 502, 503, 504, 529, 599],
}
CASES = [(status, kind) for kind, statuses in STATUSES.items() for status in statuses]


@pytest.mark.parametrize("call", [complete, stream])
@pytest.mark.parametrize(("status", "kind"), CASES)
def test_statuses(status: int, kind: str, call: Callable[[Answer], object]) -> None:
    assert kind_of(status) == kind
    headers = {"location": "https://elsewhere.example/v1"}
    error = {"error": {"message": f"Secret 4711 {KEY}", "type": "server_error"}}
    vendor = FakeVendor(httpx.Response(status, json=error, headers=headers))
    assert failing(lambda: call(vendor.handle)) == kind
    assert len(vendor.requests) == 1  # no retry, and no redirect


@pytest.mark.parametrize("call", [complete, stream])
@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("Secret 4711"),
        httpx.ConnectTimeout("x"),
        httpx.ReadTimeout("x"),
        httpx.PoolTimeout("x"),
        httpx.RemoteProtocolError("x"),
        httpx.ProxyError("x"),
    ],
)
def test_connection_problems(error: Exception, call: Callable[[Answer], object]) -> None:
    assert failing(lambda: call(error)) == "unavailable"


def test_a_partial_status_is_not_a_reply() -> None:
    assert failing(lambda: complete(httpx.Response(206, json=whole()))) == "unavailable"
    answer = httpx.Response(206, content=sse(*REPLY))
    assert failing(lambda: stream(answer)) == "unavailable"


def test_an_error_body_is_never_read() -> None:
    body = Body(b"Secret 4711")
    assert failing(lambda: complete(httpx.Response(500, stream=body))) == "unavailable"
    assert body.read == 0 and body.closed


def test_broken_compression() -> None:
    headers = {"content-encoding": "gzip"}
    answer = httpx.Response(200, headers=headers, stream=Body(b"not gzip"))
    assert failing(lambda: complete(answer)) == "unavailable"


def test_nothing_is_logged_about_the_request(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    error = {"error": {"message": f"Secret 4711 {KEY}"}}
    failing(lambda: complete(httpx.Response(400, json=error)))
    complete(httpx.Response(200, json=whole("Reply 4711")))
    assert "4711" not in caplog.text and KEY not in caplog.text


# Streams


def test_stream() -> None:
    chunks = stream_of(sse(*REPLY))
    assert text_of(chunks) == "Hi there"
    assert [c.finish_reason for c in chunks if c.finish_reason] == ["stop"]
    assert chunks[-1].finish_reason == "stop"
    usage = [c.usage for c in chunks if c.usage][-1]
    assert (usage.input_tokens, usage.output_tokens) == (7, 3)
    assert (usage.provider, usage.model) == ("standard-a", "model-1")


def test_a_stream_names_its_model_before_any_text() -> None:
    first = stream_of(sse(*REPLY))[0]
    assert first.usage is not None and first.text == ""
    assert (first.usage.provider, first.usage.model) == ("standard-a", "model-1")


@pytest.mark.parametrize("size", [1, 2, 3, 7, 1000])
@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_a_stream_can_be_split_anywhere(size: int, newline: bytes) -> None:
    text = "é\u2028\x85 end"
    chunk = json.dumps(piece(content=text), ensure_ascii=False).encode()
    raw = b"data: " + chunk + b"\n\n" + sse(piece("stop"), TOKENS)
    raw = raw.replace(b"\n", newline)
    parts = [raw[start : start + size] for start in range(0, len(raw), size)]
    chunks = stream_of(Body(*parts))
    assert text_of(chunks) == text and chunks[-1].finish_reason == "stop"


def test_comments_other_fields_and_several_data_lines() -> None:
    raw = b': ping\n\nevent: x\ndata:{"choices": [{"delta":\nid: 2\n'
    raw += b'data: {"content": "Hi"}}]}\n\n'
    assert text_of(stream_of(raw + sse(piece("stop")))) == "Hi"


def test_a_cut_off_stream_is_marked() -> None:
    assert stream_of(sse(piece(content="Hi"), piece("length")))[-1].finish_reason == "length"


def test_groq_usage_in_its_own_field() -> None:
    last = piece("stop") | {"x_groq": {"id": "r", "usage": {"prompt_tokens": 5}}}
    usage = [c.usage for c in stream_of(sse(piece(content="Hi"), last)) if c.usage][-1]
    assert usage.input_tokens == 5


BROKEN = {
    "nothing": b"",
    "no end marker": sse(*REPLY, done=False),
    "no finish reason": sse(piece(content="Hi"), TOKENS),
    "only the end marker": sse(),
    "unfinished last event": sse(*REPLY).removesuffix(b"\n\n"),
    "not JSON": b"data: {oops\n\n" + sse(*REPLY),
    "a web page": b"<html>\n\n</html>\n\n",
}


@pytest.mark.parametrize("raw", BROKEN.values(), ids=BROKEN.keys())
def test_a_stream_that_breaks_off_is_not_a_reply(raw: bytes) -> None:
    assert failing(lambda: stream_of(raw)) == "unavailable"


def test_a_connection_that_breaks_during_a_stream() -> None:
    body = Body(sse(piece(content="Hi"), done=False), then=httpx.ReadError("Secret 4711"))
    assert failing(lambda: stream_of(body)) == "unavailable"
    assert body.closed


@pytest.mark.parametrize(
    "raw", [b"data: " + b"x" * 5000, b"data: x\n" * 1000, b"data:\n" * 5000, b"x" * 5000]
)
def test_an_event_without_end(raw: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hosted_http, "MAX_EVENT_BYTES", 1000)
    body = Body(raw, then=AssertionError("read on"))
    assert failing(lambda: stream_of(body)) == "unavailable"


ERROR = {"message": "Secret 4711"}


@pytest.mark.parametrize(
    ("chunk", "kind"),
    [
        (piece(refusal="No."), "refused"),
        (piece("content_filter"), "refused"),
        (piece("content_filter", content="bad"), "refused"),
        (piece("stop", refusal="No.", content="bad"), "refused"),
        (piece("tool_calls"), "invalid"),
        (piece("a-new-reason"), "invalid"),
        ({"error": ERROR | {"type": "server_error"}}, "unavailable"),
        ({"error": ERROR | {"type": "internal_server_error"}}, "unavailable"),
        ({"error": ERROR | {"type": "service_unavailable_error"}}, "unavailable"),
        ({"error": ERROR | {"type": "rate_limit_error"}}, "rate_limited"),
        ({"error": ERROR | {"type": "insufficient_quota"}}, "rate_limited"),
        ({"error": ERROR | {"type": "policy_violation"}}, "invalid"),
        ({"error": ERROR | {"type": ["server_error"]}}, "invalid"),
        ({"error": ERROR}, "invalid"),
        ({"error": "server_error"}, "invalid"),
        (piece() | {"x_groq": {"error": "Secret 4711"}}, "invalid"),
    ],
)
def test_refusals_and_errors_inside_a_stream(chunk: Any, kind: str) -> None:
    seen: list[StreamChunk] = []

    async def run() -> None:
        answer = httpx.Response(200, content=sse(piece(content="Hi"), chunk, *REPLY))
        async for part in FakeVendor(answer).provider().stream(PROMPT):
            seen.append(part)

    assert failing(lambda: asyncio.run(run())) == kind
    assert text_of(seen) == "Hi"


def test_closing_the_stream_closes_the_connection() -> None:
    body = Body(sse(piece(content="Hi"), done=False), hang=True)

    async def run() -> None:
        stream = FakeVendor(httpx.Response(200, stream=body)).provider().stream(PROMPT)
        async for chunk in stream:
            if chunk.text:
                break
        assert not body.closed
        await stream.aclose()
        assert body.closed

    asyncio.run(run())


def test_cancelling_closes_the_connection() -> None:
    body = Body(b"", hang=True)

    async def run() -> None:
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05):
                await FakeVendor(httpx.Response(200, stream=body)).provider().complete(PROMPT)

    asyncio.run(run())
    assert body.closed


# Configuration


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "providers.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def entry(kind: str = "openai", rest: str = "") -> str:
    return f"providers:\n  a: {{ kind: {kind}, model: m, max_output_tokens: 10{rest} }}\n"


def test_each_kind_uses_its_own_address_and_key(tmp_path: Path) -> None:
    vendor = FakeVendor(httpx.Response(200, json=whole()))
    transport = httpx.MockTransport(vendor.handle)
    for kind in ("openai", "groq"):
        providers = load_providers(write(tmp_path, entry(kind)), KEYS, transport)
        reply = asyncio.run(providers["a"].complete(PROMPT))
        assert (reply.usage.provider, reply.usage.model) == ("a", "m")
    openai, groq = vendor.requests
    assert openai.url.host == "api.openai.com" and groq.url.host == "api.groq.com"
    assert openai.headers["authorization"] == f"Bearer {KEY}"
    assert groq.headers["authorization"] == f"Bearer groq-{KEY}"
    assert json.loads(groq.content)["max_completion_tokens"] == 10


def test_keys_come_from_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert load_providers(write(tmp_path, entry()))["a"].name == "a"
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        load_providers(write(tmp_path, entry()))


@pytest.mark.parametrize("key", ["", " ", "sk-4711 ", "sk-4711\n", "sk-4711\r\nX: y", "sk-4711é"])
def test_a_key_that_cannot_work_is_a_startup_error(tmp_path: Path, key: str) -> None:
    with pytest.raises(ValueError, match="GROQ_API_KEY") as error:
        load_providers(write(tmp_path, entry("groq")), {"GROQ_API_KEY": key})
    assert "4711" not in str(error.value)


@pytest.mark.parametrize(
    "text",
    [
        "providers: {}\n",
        "other: {}\n",
        "",
        entry("unknown"),
        entry(rest=", base_url: 'https://elsewhere.example'"),
        entry(rest=", key_name: OTHER_KEY"),
        entry(rest=", api_key: sk-4711"),
        entry().replace("max_output_tokens: 10", "max_output_tokens: 0"),
        entry().replace("model: m", "model: ''"),
        entry().replace("model: m, ", ""),
    ],
)
def test_mistakes_are_startup_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError) as error:
        load_providers(write(tmp_path, text), KEYS)
    assert "4711" not in str(error.value)


def test_closing_a_provider(tmp_path: Path) -> None:
    class Transport(httpx.MockTransport):
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    transport = Transport(lambda request: httpx.Response(200))
    asyncio.run(load_providers(write(tmp_path, entry()), KEYS, transport)["a"].aclose())
    assert transport.closed


# With the gateway


def example_gateway(answer: Handler) -> tuple[Gateway, FakeVendor]:
    vendor = FakeVendor(answer)
    transport = httpx.MockTransport(vendor.handle)
    providers = load_providers(EXAMPLES / "providers.yaml", ALL_KEYS, transport)
    return load_gateway(EXAMPLES / "gateway.yaml", providers)[1], vendor


def context() -> Context:
    return Context(request_id="r", tenant_id="acme", principal=Principal(id="app"), messages=PROMPT)


def by_vendor(groq: httpx.Response, openai: httpx.Response) -> Handler:
    return lambda request: groq if request.url.host == "api.groq.com" else openai


def test_an_outage_moves_to_the_next_vendor() -> None:
    answer = by_vendor(httpx.Response(503), httpx.Response(200, json=whole()))
    gateway, vendor = example_gateway(answer)
    reply = asyncio.run(gateway.call(context()))
    assert (reply.usage.provider, reply.usage.attempts) == ("openai-light", 2)
    assert len(vendor.requests) == 2


def test_a_refusal_never_moves_to_the_next_vendor() -> None:
    refusal = httpx.Response(200, json=whole(None, "stop", refusal="No."))
    gateway, vendor = example_gateway(by_vendor(refusal, httpx.Response(200, json=whole())))
    assert failing(lambda: asyncio.run(gateway.call(context()))) == "refused"
    assert len(vendor.requests) == 1


def test_a_stream_that_fails_before_its_first_text_moves_on() -> None:
    broken = httpx.Response(200, content=sse(piece(role="assistant"), done=False))
    working = httpx.Response(200, content=sse(*REPLY))
    gateway, _ = example_gateway(by_vendor(broken, working))
    chunks = asyncio.run(collect(gateway.stream(context())))
    assert text_of(chunks) == "Hi there"
    usages = [c.usage for c in chunks if c.usage]
    assert {u.provider for u in usages} == {"openai-light"} and usages[-1].attempts == 2


def test_a_refusal_before_the_first_text_of_a_stream_does_not_move_on() -> None:
    refusal = httpx.Response(200, content=sse(piece(refusal="No."), piece("stop")))
    gateway, vendor = example_gateway(by_vendor(refusal, httpx.Response(200)))
    assert failing(lambda: asyncio.run(collect(gateway.stream(context())))) == "refused"
    assert len(vendor.requests) == 1
