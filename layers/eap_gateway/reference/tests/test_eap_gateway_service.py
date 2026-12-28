"""The HTTP service, with the real pipeline and mock models, and without a network."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from eap_contracts import (
    AUDIT_UNAVAILABLE,
    BUDGET_EXCEEDED,
    Completion,
    Context,
    Decision,
    FailMode,
    Message,
    Provider,
    ProviderError,
    Stage,
    StreamChunk,
    ToolSpec,
    Usage,
)
from eap_gateway import AdmitLayer, Gateway, GatewayConfig, InMemoryLimiter
from eap_gateway.keys import Caller, InMemoryKeys, KeyStore, hash_key
from eap_gateway.service import create_app
from eap_pipeline import Pipeline, PipelineConfig
from eap_provider_mock import MockProvider

KEY, SYSTEM_KEY, OTHER_KEY = "key-app", "key-system", "key-other"
KEYS = InMemoryKeys(
    {
        hash_key(KEY): Caller(tenant_id="acme", principal_id="app"),
        hash_key(SYSTEM_KEY): Caller(tenant_id="acme", principal_id="sys", may_send_system=True),
        hash_key(OTHER_KEY): Caller(tenant_id="other", principal_id="app"),
    }
)
CONFIG = GatewayConfig.model_validate(
    {
        "default_route": "chat",
        "targets": {"primary": {"zone": "z", "timeout_ms": 5000}},
        "routes": {
            "chat": {"targets": ["primary"], "zones": ["z"], "tenants": ["acme"]},
            "open": {"targets": ["primary"], "zones": ["z"], "tenants": ["*"]},
        },
    }
)
REPLY = "Thanks, I received your message."


class Probe:
    """Records how each request ended."""

    name: str = "probe"
    stage: Stage = "finally"
    fail_mode: FailMode = "open"
    timeout_ms: int = 200

    def __init__(self) -> None:
        self.seen: list[Context] = []

    async def process(self, context: Context) -> tuple[Context, Decision]:
        self.seen.append(context)
        return context, Decision.allow()

    @property
    def last(self) -> Context:
        return self.seen[-1]


class StopWord:
    """Blocks a reply from the word STOP on, with a reason that the gateway also uses."""

    name: str = "stop_word"
    stage: Stage = "post"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 200

    async def process(self, context: Context) -> tuple[Context, Decision]:
        assert context.response is not None
        return context, self._decide(context.response.content)

    async def process_chunk(self, context: Context, chunk: str) -> tuple[str, Decision]:
        return chunk, self._decide(chunk)

    async def flush(self, context: Context) -> tuple[str, Decision]:
        return "", Decision.allow()

    def _decide(self, text: str) -> Decision:
        return Decision.block("rate_limited") if "STOP" in text else Decision.allow()


class Scripted:
    """Streams the given pieces. An exception is raised; a float is a pause in seconds."""

    name: str = "scripted"

    def __init__(self, *pieces: str | float | Exception) -> None:
        self.pieces = pieces
        self.closed = False

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        return Completion(text="".join([chunk.text async for chunk in self.stream(messages)]))

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        try:
            for piece in self.pieces:
                match piece:
                    case Exception():
                        raise piece
                    case float():
                        await asyncio.sleep(piece)
                    case str():
                        yield StreamChunk(text=piece)
        finally:
            self.closed = True


def make_app(
    provider: Provider | None = None,
    probe: Probe | None = None,
    keys: KeyStore = KEYS,
    limit: int = 100,
    **options: Any,
) -> FastAPI:
    pipeline = Pipeline(
        PipelineConfig.model_validate(
            {
                "pre": ["gateway.admit"],
                "call": "gateway",
                "post": ["stop_word"],
                "finally": ["probe"],
            }
        ),
        layers=[AdmitLayer(CONFIG, InMemoryLimiter(limit)), StopWord(), probe or Probe()],
        call=Gateway(CONFIG, {"primary": provider or MockProvider()}),
    )
    return create_app(pipeline, CONFIG, keys, **options)


def body(**changes: Any) -> dict[str, Any]:
    return {"model": "chat", "messages": [{"role": "user", "content": "hello"}], **changes}


def request(
    app: FastAPI,
    method: str = "POST",
    path: str = "/v1/chat/completions",
    key: str | None = KEY,
    **options: Any,
) -> httpx.Response:
    headers = {"authorization": f"Bearer {key}"} if key is not None else {}
    headers |= options.pop("headers", {})

    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, headers=headers, **options)

    return asyncio.run(go())


def ask(app: FastAPI, key: str | None = KEY, **changes: Any) -> httpx.Response:
    return request(app, key=key, json=body(**changes))


def error(response: httpx.Response) -> tuple[int, str, str | None]:
    """Status, code, and parameter, after checking the parts every error has."""
    data = response.json()
    assert list(data) == ["error"]
    assert set(data["error"]) == {"message", "type", "param", "code"}
    assert response.headers["x-should-retry"] == "false"
    return response.status_code, data["error"]["code"], data["error"]["param"]


def events(response: httpx.Response) -> list[Any]:
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "content-length" not in response.headers
    blocks = response.text.split("\n\n")
    assert blocks.pop() == ""
    lines = [block.removeprefix("data: ") for block in blocks]
    return [line if line == "[DONE]" else json.loads(line) for line in lines]


def streamed_text(parts: list[Any]) -> str:
    choices = [choice for part in parts if "choices" in part for choice in part["choices"]]
    return "".join(choice["delta"].get("content", "") for choice in choices)


# Whole replies


def test_a_whole_reply_looks_like_the_openai_api() -> None:
    probe = Probe()
    response = ask(make_app(probe=probe))
    data = response.json()
    assert response.status_code == 200
    assert data["object"] == "chat.completion"
    assert data["model"] == "chat"
    assert data["choices"] == [
        {
            "index": 0,
            "message": {"role": "assistant", "content": REPLY, "refusal": None},
            "logprobs": None,
            "finish_reason": "stop",
        }
    ]
    assert data["usage"] == {"prompt_tokens": 2, "completion_tokens": 8, "total_tokens": 10}
    assert data["id"] == f"chatcmpl-{probe.last.request_id}"
    assert response.headers["x-request-id"] == probe.last.request_id
    assert response.headers["cache-control"] == "no-store"


def test_a_reply_cut_off_by_the_model_says_so() -> None:
    app = make_app(MockProvider("length"))
    assert ask(app).json()["choices"][0]["finish_reason"] == "length"
    parts = events(ask(app, stream=True))
    assert parts[-2]["choices"][0]["finish_reason"] == "length"


def test_every_request_gets_its_own_id() -> None:
    probe = Probe()
    app = make_app(probe=probe)
    ask(app)
    request(app, json=body(), headers={"x-request-id": "chosen-by-the-client"})
    assert len({context.request_id for context in probe.seen} - {"chosen-by-the-client"}) == 2


# Who is calling


def test_tenant_and_caller_come_from_the_key_only() -> None:
    probe = Probe()
    request(
        make_app(probe=probe),
        json=body(),
        headers={"x-tenant-id": "other", "x-user": "admin"},
    )
    assert probe.last.tenant_id == "acme"
    assert probe.last.principal is not None and probe.last.principal.id == "app"
    assert probe.last.metadata["gateway"] == {"route": "chat"}


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/models"])
@pytest.mark.parametrize(
    "value", [None, "", "Bearer", "Bearer ", "Bearer wrong", f"Basic {KEY}", KEY, hash_key(KEY)]
)
def test_a_wrong_key_is_refused(path: str, value: str | None) -> None:
    headers = {} if value is None else {"authorization": value}
    method = "GET" if path == "/v1/models" else "POST"
    response = request(make_app(), method, path, key=None, headers=headers)
    assert error(response) == (401, "invalid_api_key", None)
    assert response.headers["www-authenticate"] == "Bearer"


def test_the_key_hash_is_not_a_key() -> None:
    assert error(ask(make_app(), key=hash_key(KEY)))[0] == 401


def test_an_unknown_caller_is_refused_before_the_body_is_read() -> None:
    response = request(make_app(max_body_bytes=1), key="wrong", content=b"x" * 1000)
    assert response.status_code == 401


def test_the_scheme_may_be_written_in_lower_case() -> None:
    headers = {"authorization": f"bearer {KEY}"}
    assert request(make_app(), key=None, headers=headers, json=body()).status_code == 200


def test_models_lists_only_the_callers_routes() -> None:
    app = make_app()
    for key, names in ((KEY, ["chat", "open"]), (OTHER_KEY, ["open"])):
        data = request(app, "GET", "/v1/models", key=key).json()
        assert data["object"] == "list"
        assert [model["id"] for model in data["data"]] == names


def test_health_needs_no_key_and_shows_nothing() -> None:
    response = request(make_app(), "GET", "/health", key=None)
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


# What is accepted


@pytest.mark.parametrize(
    ("changes", "param"),
    [
        ({"temperature": 0.5}, "temperature"),
        ({"max_tokens": 5}, "max_tokens"),
        ({"tools": []}, "tools"),
        ({"n": 1}, "n"),
        ({"model": ""}, "model"),
        ({"model": None}, "model"),
        ({"messages": []}, "messages"),
        ({"messages": [{"role": "tool", "content": "x"}]}, "messages.0.role"),
        ({"messages": [{"role": "user", "content": ""}]}, "messages.0.content"),
        (
            {"messages": [{"role": "user", "content": [{"type": "text", "text": "x"}]}]},
            "messages.0.content",
        ),
        ({"messages": [{"role": "user", "content": "x", "name": "y"}]}, "messages.0.name"),
        ({"stream": "yes"}, "stream"),
        ({"stream": 1}, "stream"),
        ({"stream": True, "stream_options": {"other": True}}, "stream_options.other"),
        ({"stream_options": {"include_usage": True}}, None),
        ({"metadata": {"gateway": {"route": "open"}}}, "metadata"),
    ],
)
def test_anything_unsupported_is_refused_by_name(
    changes: dict[str, Any], param: str | None
) -> None:
    probe = Probe()
    assert error(ask(make_app(probe=probe), **changes)) == (400, "invalid_request", param)
    assert not probe.seen


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not json",
        b"[]",
        b"null",
        b"\xff\xfe",
        b'{"model": "chat", "messages": [{"role": "user", "content": "\\ud800"}]}',
        b'{"a":' * 5000,
        b"[" * 100_000,
    ],
)
def test_a_body_that_cannot_be_read_is_refused(content: bytes) -> None:
    assert error(request(make_app(), content=content))[:2] == (400, "invalid_request")


def test_a_long_parameter_name_is_cut() -> None:
    data = request(make_app(), json=body() | {"x" * 5000: 1}).json()["error"]
    assert data["param"] == "x" * 100
    assert data["message"].startswith("The parameter 'xxx") and len(data["message"]) < 200


def test_null_for_the_stream_settings_means_not_set() -> None:
    assert ask(make_app(), stream=None, stream_options=None).status_code == 200


def test_errors_never_repeat_the_prompt() -> None:
    secret = "jane.doe@example.com"
    messages = [{"role": secret, "content": secret}]
    for changes in ({"messages": messages}, {"messages": secret}, {"stream": secret}):
        assert secret not in ask(make_app(), **changes).text


@pytest.mark.parametrize("role", ["system", "developer"])
def test_system_messages_need_a_key_that_allows_them(role: str) -> None:
    messages = [{"role": "user", "content": "hi"}, {"role": role, "content": "Be brief."}]
    probe = Probe()
    app = make_app(probe=probe)
    assert error(ask(app, messages=messages)) == (400, "invalid_request", "messages.1.role")
    assert not probe.seen
    assert ask(app, key=SYSTEM_KEY, messages=messages).status_code == 200
    assert probe.last.messages[1] == Message(role="system", content="Be brief.")


def test_a_body_over_the_limit_is_refused() -> None:
    size = len(json.dumps(body()).encode())
    content = json.dumps(body()).encode()
    assert request(make_app(max_body_bytes=size), content=content).status_code == 200
    response = request(make_app(max_body_bytes=size - 1), content=content)
    assert error(response) == (413, "request_too_large", None)


def test_a_body_that_never_ends_is_refused() -> None:
    async def slow() -> AsyncGenerator[bytes, None]:
        yield b"{"
        await asyncio.sleep(5)

    response = request(make_app(body_timeout_s=0.05), content=slow())
    assert error(response) == (408, "request_timeout", None)


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [("GET", "/", 404), ("GET", "/docs", 404), ("GET", "/openapi.json", 404)]
    + [("GET", "/v1/chat/completions", 405)],
)
def test_other_endpoints_do_not_exist(method: str, path: str, status: int) -> None:
    assert error(request(make_app(), method, path))[:2] == (status, "invalid_request")


# How it ends


@pytest.mark.parametrize("stream", [False, True])
def test_unknown_and_forbidden_models_look_the_same(stream: bool) -> None:
    app = make_app()
    forbidden = ask(app, key=OTHER_KEY, model="chat", stream=stream)
    unknown = ask(app, key=OTHER_KEY, model="no-such-model", stream=stream)
    assert error(forbidden) == error(unknown) == (404, "model_not_found", "model")
    assert forbidden.json() == unknown.json()


@pytest.mark.parametrize("stream", [False, True])
def test_over_the_limit(stream: bool) -> None:
    app = make_app(limit=1)
    assert ask(app, stream=stream).status_code == 200
    assert error(ask(app, stream=stream)) == (429, "rate_limited", None)


class OutOfBudget:
    """Stands in for finops.budget_check, which the gateway doesn't depend on."""

    name: str = "budget"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 200

    def __init__(
        self, stage: Stage = "pre", fails: bool = False, reason: str = BUDGET_EXCEEDED
    ) -> None:
        self.stage = stage
        self.fails = fails
        self.reason = reason

    async def process(self, context: Context) -> tuple[Context, Decision]:
        if self.fails:
            raise RuntimeError("store down")
        return context, Decision.block(self.reason)


def budget_app(layer: OutOfBudget) -> FastAPI:
    stages: dict[str, list[str]] = {"pre": ["gateway.admit"], "post": []}
    stages[layer.stage].append(layer.name)
    pipeline = Pipeline(
        PipelineConfig.model_validate({**stages, "call": "gateway"}),
        layers=[AdmitLayer(CONFIG, InMemoryLimiter(100)), layer],
        call=Gateway(CONFIG, {"primary": MockProvider()}),
    )
    return create_app(pipeline, CONFIG, KEYS)


@pytest.mark.parametrize("stream", [False, True])
def test_a_used_up_budget_is_insufficient_quota(stream: bool) -> None:
    response = ask(budget_app(OutOfBudget()), stream=stream)
    assert error(response) == (429, "insufficient_quota", None)
    assert not any(digit in response.json()["error"]["message"] for digit in "0123456789")


@pytest.mark.parametrize("stream", [False, True])
def test_an_unwritable_audit_log_is_service_unavailable(stream: bool) -> None:
    # The audit gate stands in the same place; the gateway doesn't depend on it either.
    response = ask(budget_app(OutOfBudget(reason=AUDIT_UNAVAILABLE)), stream=stream)
    assert error(response) == (503, "service_unavailable", None)
    assert "try again later" in response.json()["error"]["message"]


def test_audit_unavailable_after_the_model_is_a_policy_block() -> None:
    layer = OutOfBudget(stage="post", reason=AUDIT_UNAVAILABLE)
    assert error(ask(budget_app(layer)))[:2] == (403, "blocked")


@pytest.mark.parametrize("layer", [OutOfBudget(stage="post"), OutOfBudget(fails=True)])
def test_only_a_budget_decided_before_the_model_is_insufficient_quota(layer: OutOfBudget) -> None:
    assert error(ask(budget_app(layer)))[:2] == (403, "blocked")


@pytest.mark.parametrize("stream", [False, True])
def test_blocked_by_a_layer(stream: bool) -> None:
    response = ask(make_app(Scripted("STOP here")), stream=stream)
    assert error(response) == (403, "blocked", None)
    assert "usage policy" in response.json()["error"]["message"]
    assert "stop_word" not in response.text and "STOP" not in response.text
    assert response.json()["error"]["type"] == "invalid_request_error"


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("failure", [ProviderError("unavailable"), RuntimeError("secret text")])
def test_no_model_answered(stream: bool, failure: Exception) -> None:
    response = ask(make_app(Scripted(failure)), stream=stream)
    assert error(response) == (502, "model_unavailable", None)
    assert "secret" not in response.text
    assert "x-request-id" in response.headers
    assert response.json()["error"]["type"] == "server_error"
    assert "unavailable right now" in response.json()["error"]["message"]


@pytest.mark.parametrize("stream", [False, True])
def test_a_refusal_is_answered_like_a_block(stream: bool) -> None:
    probe = Probe()
    response = ask(make_app(Scripted(ProviderError("refused")), probe), stream=stream)
    assert error(response) == (403, "blocked", None)
    assert "usage policy" in response.json()["error"]["message"]
    assert "try again" not in response.text
    assert response.headers["x-should-retry"] == "false"
    assert (probe.last.outcome, probe.last.metadata["pipeline"]["error"]) == (
        "blocked",
        "model_refused",
    )


def test_a_refusal_after_the_first_text_is_marked_in_the_stream() -> None:
    provider = Scripted("Fine so far. ", ProviderError("refused"))
    parts = events(ask(make_app(provider), stream=True))
    assert parts[-1] == "[DONE]"
    text = streamed_text(parts[:-1])
    assert text.startswith("Fine so far. \n\n") and text.endswith("usage policy.")
    assert parts[-2]["choices"][0]["finish_reason"] == "content_filter"


# Streams


def test_a_stream_looks_like_the_openai_api() -> None:
    probe = Probe()
    response = ask(make_app(MockProvider(chunk_size=10), probe), stream=True)
    parts = events(response)
    assert parts[-1] == "[DONE]"
    chunks = parts[:-1]
    assert {chunk["object"] for chunk in chunks} == {"chat.completion.chunk"}
    assert {chunk["id"] for chunk in chunks} == {f"chatcmpl-{probe.last.request_id}"}
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant", "content": REPLY[:10]}
    assert chunks[1]["choices"][0]["delta"] == {"content": REPLY[10:20]}
    assert [chunk["choices"][0]["finish_reason"] for chunk in chunks[-2:]] == [None, "stop"]
    assert chunks[-1]["choices"][0]["delta"] == {}
    assert streamed_text(chunks) == REPLY
    assert not any("usage" in chunk for chunk in chunks)
    assert response.headers["x-request-id"] == probe.last.request_id
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-accel-buffering"] == "no"


def test_usage_is_sent_when_asked_for() -> None:
    parts = events(ask(make_app(), stream=True, stream_options={"include_usage": True}))
    assert parts[-2]["choices"] == []
    assert parts[-2]["usage"] == {"prompt_tokens": 2, "completion_tokens": 8, "total_tokens": 10}
    parts = events(ask(make_app(), stream=True, stream_options={"include_usage": False}))
    assert not any("usage" in part for part in parts)


def test_an_empty_reply_is_a_complete_stream() -> None:
    parts = events(ask(make_app(Scripted()), stream=True))
    assert parts[-1] == "[DONE]"
    assert streamed_text(parts[:-1]) == ""
    assert parts[-2]["choices"][0]["finish_reason"] == "stop"


def test_a_block_after_the_first_text_is_marked_in_the_stream() -> None:
    parts = events(ask(make_app(Scripted("Fine so far. ", "STOP", "more")), stream=True))
    assert parts[-1] == "[DONE]"
    text = streamed_text(parts[:-1])
    assert text.startswith("Fine so far. \n\n") and text.endswith("usage policy.")
    assert "STOP" not in text and "more" not in text
    assert parts[-2]["choices"][0]["finish_reason"] == "content_filter"


def test_a_failure_after_the_first_text_is_an_error_event() -> None:
    provider = Scripted("Fine so far.", RuntimeError("secret text"))
    parts = events(ask(make_app(provider), stream=True))
    assert parts[-1]["error"]["code"] == "model_unavailable"
    assert "[DONE]" not in parts
    assert streamed_text(parts[:-1]) == "Fine so far."  # the message is in the event only
    assert "secret" not in str(parts)


def test_text_cannot_start_an_event_of_its_own() -> None:
    nasty = "a\n\ndata: [DONE]\r\n\r\ndata: {}  \x85"
    parts = events(ask(make_app(Scripted(nasty)), stream=True))
    assert len(parts) == 3
    assert streamed_text(parts[:-1]) == nasty


@pytest.mark.parametrize("stream", [False, True])
def test_text_that_is_not_valid_unicode_does_not_break_the_reply(stream: bool) -> None:
    response = ask(make_app(Scripted("bad \ud800 text")), stream=stream)
    assert response.status_code == 200 and "\\ud800" in response.text


# A client that leaves, and failures of the service itself

Event = dict[str, Any]


def call_asgi(app: FastAPI, leave_after: Callable[[Event], bool], **changes: Any) -> list[Event]:
    """Send one request, and leave after the event for which `leave_after` is true."""
    content = json.dumps(body(**changes)).encode()
    sent: list[Event] = []

    async def go() -> None:
        left = asyncio.Event()
        incoming: list[Event] = [{"type": "http.request", "body": content, "more_body": False}]

        async def receive() -> Event:
            if incoming:
                if leave_after({"type": "start"}):
                    asyncio.get_running_loop().call_later(0.05, left.set)
                return incoming.pop()
            await left.wait()
            return {"type": "http.disconnect"}

        async def send(event: Any) -> None:
            sent.append(event)
            if leave_after(event):
                left.set()

        headers = [(b"authorization", f"Bearer {KEY}".encode())]
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/v1/chat/completions",
            "raw_path": b"/v1/chat/completions",
            "query_string": b"",
            "root_path": "",
            "headers": headers,
            "client": ("test", 1),
            "server": ("test", 80),
        }
        async with asyncio.timeout(3):
            await app(scope, receive, send)

    asyncio.run(go())
    return sent


def test_the_model_is_stopped_when_the_client_leaves_a_stream() -> None:
    probe, provider = Probe(), Scripted("Hello", 60.0, "never")
    sent = call_asgi(
        make_app(provider, probe), lambda e: e["type"] == "http.response.body", stream=True
    )
    assert b"Hello" in sent[-1]["body"] and sent[-1]["more_body"]
    assert provider.closed
    assert (len(probe.seen), probe.last.outcome) == (1, "error")
    assert probe.last.metadata["pipeline"]["error"] == "cancelled"


@pytest.mark.parametrize("stream", [False, True])
def test_the_model_is_stopped_when_the_client_leaves_before_the_first_text(stream: bool) -> None:
    probe, provider = Probe(), Scripted(60.0, "never")
    sent = call_asgi(make_app(provider, probe), lambda e: e["type"] == "start", stream=stream)
    assert sent == []
    assert provider.closed
    assert probe.last.metadata["pipeline"]["error"] == "cancelled"


class BrokenKeys:
    async def find(self, key_hash: str) -> Caller | None:
        raise ConnectionError("secret text")


class BrokenRunner:
    async def run(self, context: Context) -> Any:
        raise RuntimeError("secret text")

    def stream(self, context: Context) -> Any:
        raise RuntimeError("secret text")


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "app",
    [make_app(keys=BrokenKeys()), create_app(BrokenRunner(), CONFIG, KEYS)],
    ids=["keys", "runner"],
)
def test_an_unexpected_failure_is_not_shown_or_logged(
    app: FastAPI, stream: bool, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        response = ask(app, stream=stream)
    assert error(response) == (500, "internal_error", None)
    assert "secret" not in response.text and "secret" not in caplog.text
    assert "service: " in caplog.text


def test_prompts_replies_and_keys_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        app = make_app(MockProvider("pii"))
        for stream in (False, True):
            ask(app, messages=[{"role": "user", "content": "my secret"}], stream=stream)
    for text in ("my secret", "jane.doe", KEY, hash_key(KEY)):
        assert text not in caplog.text


def test_requests_at_the_same_time_do_not_mix() -> None:
    class Echo:
        name: str = "echo"

        async def complete(
            self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
        ) -> Completion:
            await asyncio.sleep(0.01)
            return Completion(text=messages[-1].content, usage=Usage())

    async def go() -> list[str]:
        transport = httpx.ASGITransport(app=make_app(Echo()))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:

            def one(number: int) -> Awaitable[httpx.Response]:
                messages = [{"role": "user", "content": f"message {number}"}]
                headers = {"authorization": f"Bearer {KEY}"}
                url = "/v1/chat/completions"
                return client.post(url, json=body(messages=messages), headers=headers)

            responses = await asyncio.gather(*[one(number) for number in range(30)])
        return [response.json()["choices"][0]["message"]["content"] for response in responses]

    assert asyncio.run(go()) == [f"message {number}" for number in range(30)]
