import asyncio
import logging
import runpy
import time
from collections.abc import AsyncGenerator, Sequence
from pathlib import Path
from typing import Any

import pytest

# `import ...` sorts before `from ... import ...`, so this order is valid for any layer name.
import eap_contracts as contracts
from eap_contracts import Completion, Context, Message, ProviderError, StreamChunk, ToolSpec, Usage
from eap_gateway import Gateway, GatewayConfig, NoTargetAvailable, RouteNotAllowed

EXAMPLES = Path(__file__).parents[1] / "examples"
FALLBACK = ["unavailable", "rate_limited", "auth"]
NO_FALLBACK = ["invalid", "refused"]


class Fake:
    """Replies with its name, or does what it is told. Remembers what happened to it."""

    def __init__(
        self,
        name: str,
        error: Exception | None = None,
        delay: float = 0,
        chunks: Sequence[StreamChunk] | None = None,
        break_after: int | None = None,
    ) -> None:
        self.name = name
        self.error = error
        self.delay = delay
        self.chunks = [StreamChunk(text=f"{name} "), StreamChunk(text="reply")]
        if chunks is not None:
            self.chunks = list(chunks)
        self.break_after = break_after
        self.calls: list[list[Message]] = []
        self.closed = 0

    def usage(self) -> Usage:
        return Usage(input_tokens=2, output_tokens=3, provider=self.name, model="m")

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        self.calls.append(list(messages))
        for message in messages:
            message.content += f" (seen by {self.name})"
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return Completion(text=f"{self.name} reply", usage=self.usage())

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        self.calls.append(list(messages))
        try:
            await asyncio.sleep(self.delay)
            if self.error and self.break_after is None:
                raise self.error
            for number, chunk in enumerate(self.chunks):
                if number == self.break_after and self.error:
                    raise self.error
                yield chunk
            yield StreamChunk(usage=self.usage())
        finally:
            self.closed += 1


class WholeOnly:
    """A provider that can't stream."""

    name = "whole"

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        return Completion(text="whole reply", usage=Usage(output_tokens=5), finish_reason="length")


def config(count: int = 2, timeout_ms: int = 5000) -> GatewayConfig:
    names = ["first", "second", "third"][:count]
    return GatewayConfig.model_validate(
        {
            "default_route": "chat",
            "targets": {name: {"zone": "z", "timeout_ms": timeout_ms} for name in names},
            "routes": {"chat": {"targets": names, "zones": ["z"], "tenants": ["acme"]}},
        }
    )


def gateway(*providers: Any, timeout_ms: int = 5000, router: Any = None) -> Gateway:
    by_name = dict(zip(["first", "second", "third"], providers, strict=False))
    return Gateway(config(len(providers), timeout_ms), by_name, router)


def request(tenant: str = "acme", **metadata: Any) -> Context:
    return Context(
        request_id="r1",
        tenant_id=tenant,
        messages=[Message(role="user", content="hello")],
        metadata=metadata,
    )


def call(gate: Gateway, context: Context | None = None) -> Completion:
    return asyncio.run(gate.call(context or request()))


def stream(gate: Gateway, context: Context | None = None) -> list[StreamChunk]:
    async def go() -> list[StreamChunk]:
        return [chunk async for chunk in gate.stream(context or request())]

    return asyncio.run(go())


def text(chunks: list[StreamChunk]) -> str:
    return "".join(chunk.text for chunk in chunks)


def test_it_implements_the_interfaces() -> None:
    assert isinstance(gateway(Fake("a")), contracts.StreamingCall)
    assert gateway(Fake("a")).name == "gateway"


# --- Whole replies ---


def test_the_first_target_answers() -> None:
    first, second = Fake("a"), Fake("b")
    reply = call(gateway(first, second))
    assert reply.text == "a reply"
    assert reply.usage == Usage(
        input_tokens=2, output_tokens=3, provider="a", model="m", attempts=1
    )
    assert second.calls == []


@pytest.mark.parametrize("kind", FALLBACK)
def test_an_outage_moves_to_the_next_target(kind: Any) -> None:
    reply = call(gateway(Fake("a", ProviderError(kind)), Fake("b")))
    assert reply.text == "b reply"
    assert (reply.usage.provider, reply.usage.attempts) == ("b", 2)


def test_a_slow_target_moves_to_the_next_one() -> None:
    reply = call(gateway(Fake("a", delay=30), Fake("b"), timeout_ms=30))
    assert (reply.text, reply.usage.attempts) == ("b reply", 2)


@pytest.mark.parametrize(
    "error",
    [ProviderError(kind) for kind in NO_FALLBACK]  # type: ignore[arg-type]
    + [RuntimeError("bug"), TimeoutError("the provider's own, not ours")],
)
def test_everything_else_ends_the_request(error: Exception) -> None:
    second = Fake("b")
    with pytest.raises(type(error)):
        call(gateway(Fake("a", error), second))
    assert second.calls == []


def test_a_wrong_return_value_ends_the_request() -> None:
    class Wrong(Fake):
        async def complete(
            self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
        ) -> Any:
            return "text"

    second = Fake("b")
    with pytest.raises(TypeError):
        call(gateway(Wrong("a"), second))
    assert second.calls == []


def test_a_refusal_by_the_second_target_is_final() -> None:
    third = Fake("c")
    down, refused = ProviderError("unavailable"), ProviderError("refused")
    with pytest.raises(ProviderError) as error:
        call(gateway(Fake("a", down), Fake("b", refused), third))
    assert error.value.kind == "refused"
    assert third.calls == []


def test_when_every_target_fails() -> None:
    down = ProviderError("unavailable")
    with pytest.raises(NoTargetAvailable):
        call(gateway(Fake("a", down), Fake("b", down)))
    with pytest.raises(NoTargetAvailable):
        stream(gateway(Fake("a", down), Fake("b", down)))


def test_each_target_is_tried_once() -> None:
    first = Fake("a", ProviderError("unavailable"))
    call(gateway(first, Fake("b")))
    assert len(first.calls) == 1


def test_a_failed_target_cannot_change_the_messages_of_the_next_one() -> None:
    first, second = Fake("a", ProviderError("unavailable")), Fake("b")
    context = request()
    call(gateway(first, second), context)
    assert second.calls[0][0].content == "hello (seen by b)"
    assert context.messages[0].content == "hello"


def test_cancelling_stops_at_once() -> None:
    second = Fake("b")
    gate = gateway(Fake("a", delay=30), second)

    async def go() -> None:
        async with asyncio.timeout(0.05):
            await gate.call(request())

    started = time.perf_counter()
    with pytest.raises(TimeoutError):
        asyncio.run(go())
    assert time.perf_counter() - started < 5
    assert second.calls == []


# --- Streamed replies ---


def test_streaming_passes_on_text_and_usage() -> None:
    first = Fake("a")
    chunks = stream(gateway(first, Fake("b")))
    assert text(chunks) == "a reply"
    assert chunks[-1].usage is not None
    assert (chunks[-1].usage.provider, chunks[-1].usage.attempts) == ("a", 1)
    assert chunks[0].usage is None
    assert first.closed == 1


@pytest.mark.parametrize("kind", FALLBACK)
def test_streaming_falls_back_before_the_first_text(kind: Any) -> None:
    first = Fake("a", ProviderError(kind))
    chunks = stream(gateway(first, Fake("b")))
    assert text(chunks) == "b reply"
    assert chunks[-1].usage is not None and chunks[-1].usage.attempts == 2
    assert first.closed == 1


def test_streaming_falls_back_when_the_first_text_is_late() -> None:
    first = Fake("a", delay=30)
    chunks = stream(gateway(first, Fake("b"), timeout_ms=30))
    assert text(chunks) == "b reply"
    assert first.closed == 1


def test_usage_before_the_first_text_does_not_count_as_text() -> None:
    early = [StreamChunk(usage=Usage(input_tokens=9, provider="a")), StreamChunk(text="")]
    first = Fake("a", ProviderError("unavailable"), chunks=[*early, *early], break_after=2)
    chunks = stream(gateway(first, Fake("b")))
    assert text(chunks) == "b reply"
    assert all(chunk.usage is None or chunk.usage.provider == "b" for chunk in chunks)


def test_early_usage_is_passed_on_when_the_target_answers() -> None:
    early = StreamChunk(usage=Usage(input_tokens=9, provider="a"))
    chunks = stream(gateway(Fake("a", chunks=[early, StreamChunk(text="hi")])))
    assert chunks[0].usage is not None
    assert (chunks[0].usage.input_tokens, chunks[0].usage.attempts) == (9, 1)
    assert [chunk.text for chunk in chunks] == ["", "hi", ""]


def test_no_fallback_after_the_first_text() -> None:
    first, second = Fake("a", ProviderError("unavailable"), break_after=1), Fake("b")
    got = []

    async def go() -> None:
        async for chunk in gateway(first, second).stream(request()):
            got.append(chunk.text)

    with pytest.raises(ProviderError):
        asyncio.run(go())
    assert got == ["a "]
    assert second.calls == []
    assert first.closed == 1


@pytest.mark.parametrize("kind", NO_FALLBACK)
def test_streaming_does_not_fall_back_after_a_refusal(kind: Any) -> None:
    second = Fake("b")
    with pytest.raises(ProviderError):
        stream(gateway(Fake("a", ProviderError(kind)), second))
    assert second.calls == []


def test_the_time_limit_ends_with_the_first_text() -> None:
    class Slow(Fake):
        async def stream(
            self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
        ) -> AsyncGenerator[StreamChunk, None]:
            yield StreamChunk(text="one ")
            await asyncio.sleep(0.3)
            yield StreamChunk(text="two")

    assert text(stream(gateway(Slow("a"), Fake("b"), timeout_ms=100))) == "one two"


def test_leaving_early_stops_the_model() -> None:
    first = Fake("a")

    async def go() -> None:
        source = gateway(first, Fake("b")).stream(request())
        assert (await anext(source)).text == "a "
        await source.aclose()
        assert first.closed == 1  # at once, not when Python cleans up

    asyncio.run(go())


def test_a_stream_without_text_is_an_empty_reply() -> None:
    second = Fake("b")
    chunks = stream(gateway(Fake("a", chunks=[]), second))
    assert text(chunks) == ""
    assert second.calls == []


def test_a_wrong_chunk_ends_the_request() -> None:
    class Wrong(Fake):
        async def stream(
            self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
        ) -> AsyncGenerator[Any, None]:
            yield "text"

    second = Fake("b")
    with pytest.raises(TypeError):
        stream(gateway(Wrong("a"), second))
    assert second.calls == []


def test_a_provider_that_cannot_stream_sends_one_piece() -> None:
    chunks = stream(gateway(WholeOnly()))
    assert [chunk.text for chunk in chunks] == ["whole reply"]
    assert chunks[0].usage == Usage(output_tokens=5, attempts=1)
    assert chunks[0].finish_reason == "length"


def test_the_finish_reason_is_passed_on() -> None:
    assert call(gateway(WholeOnly())).finish_reason == "length"
    chunks = [StreamChunk(text="a"), StreamChunk(finish_reason="length")]
    streamed = stream(gateway(Fake("first", chunks=chunks)))
    assert [chunk.finish_reason for chunk in streamed] == [None, "length", None]


def test_a_target_that_cannot_be_closed_does_not_stop_the_fallback() -> None:
    class Stuck(Fake):
        async def stream(
            self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
        ) -> AsyncGenerator[StreamChunk, None]:
            try:
                yield StreamChunk()
                await asyncio.sleep(30)
                yield StreamChunk(text="late")
            finally:
                raise RuntimeError("close failed")

    class BadClose:
        """Fails in `aclose` itself."""

        name = "bad"

        def stream(self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()) -> Any:
            return self

        async def complete(
            self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
        ) -> Completion:
            raise NotImplementedError

        def __aiter__(self) -> Any:
            return self

        async def __anext__(self) -> StreamChunk:
            raise ProviderError("unavailable")

        async def aclose(self) -> None:
            raise RuntimeError("close failed")

    assert text(stream(gateway(BadClose(), Fake("b")))) == "b reply"
    with pytest.raises(RuntimeError):  # raised while reading, so it is an unknown error
        stream(gateway(Stuck("a"), Fake("b"), timeout_ms=30))


# --- Routes ---


@pytest.mark.parametrize(
    "context",
    [
        request("other"),
        request(""),
        request(gateway={"route": "unknown"}),
        request(gateway={"route": None}),
        request(gateway={"route": ["chat"]}),
        request(gateway="chat"),
        request(gateway=None),
    ],
)
def test_routes_that_are_not_allowed(context: Context) -> None:
    first = Fake("a")
    with pytest.raises(RouteNotAllowed):
        call(gateway(first), context)
    with pytest.raises(RouteNotAllowed):
        stream(gateway(first), context)
    assert first.calls == []


def test_the_default_route_is_used_without_a_choice() -> None:
    choices: list[dict[str, Any]] = [{}, {"gateway": {}}, {"gateway": {"route": "chat"}}]
    for metadata in choices:
        assert call(gateway(Fake("a")), request(**metadata)).text == "a reply"


# --- Routers ---


class Fixed:
    def __init__(self, *names: str) -> None:
        self.names = names

    async def order(self, context: Context, targets: Sequence[str]) -> Sequence[str]:
        context.messages[0].content = "changed"
        return self.names


def test_a_router_may_reorder_and_leave_out() -> None:
    assert call(gateway(Fake("a"), Fake("b"), router=Fixed("second", "first"))).text == "b reply"
    down = Fake("b", ProviderError("unavailable"))
    with pytest.raises(NoTargetAvailable):
        call(gateway(Fake("a"), down, router=Fixed("second")))


def test_a_router_cannot_change_the_request() -> None:
    first = Fake("a")
    call(gateway(first, router=Fixed("first")))
    assert first.calls[0][0].content.startswith("hello")


@pytest.mark.parametrize("names", [(), ("third",), ("first", "third"), ("first", "first")])
def test_a_router_cannot_leave_its_route(names: tuple[str, ...]) -> None:
    first = Fake("a")
    with pytest.raises(ValueError, match="own targets"):
        call(gateway(first, Fake("b"), router=Fixed(*names)))
    assert first.calls == []


def test_the_example_router() -> None:
    router = runpy.run_path(str(EXAMPLES / "long_prompt_router.py"))["LongPromptRouter"]

    def answered_by(content: str, router: Any) -> str | None:
        context = request()
        context.messages[0].content = content
        return call(gateway(Fake("a"), Fake("b"), router=router), context).usage.provider

    assert answered_by("x" * 10, router("second", over_chars=10)) == "a"
    assert answered_by("x" * 11, router("second", over_chars=10)) == "b"
    assert answered_by("x" * 11, router("third", over_chars=10)) == "a"  # not in this route
    down = gateway(
        Fake("a"), Fake("b", ProviderError("unavailable")), router=router("second", over_chars=0)
    )
    assert call(down).usage.provider == "a"


# --- Logs and setup ---


def test_logs_have_kinds_only(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="eap_gateway")
    call(gateway(Fake("a", ProviderError("auth")), Fake("b")))
    call(gateway(Fake("a", delay=30), Fake("b"), timeout_ms=20))
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("ERROR", "first: auth"),
        ("WARNING", "first: timeout"),
    ]


def test_provider_errors_hide_their_cause() -> None:
    with pytest.raises(NoTargetAvailable) as error:
        call(gateway(Fake("a", ProviderError("unavailable"))))
    assert str(error.value) == ""
    assert str(ProviderError("refused")) == "refused"


@pytest.mark.parametrize("names", [["first"], ["first", "second", "extra"], []])
def test_providers_must_match_the_targets(names: list[str]) -> None:
    with pytest.raises(ValueError, match="targets without a provider"):
        Gateway(config(), {name: Fake(name) for name in names})


def test_many_requests_at_once() -> None:
    gate = gateway(Fake("a", ProviderError("unavailable")), Fake("b", delay=0.01))

    async def go() -> list[Completion]:
        return await asyncio.gather(*(gate.call(request()) for _ in range(50)))

    assert {(r.text, r.usage.attempts) for r in asyncio.run(go())} == {("b reply", 2)}
