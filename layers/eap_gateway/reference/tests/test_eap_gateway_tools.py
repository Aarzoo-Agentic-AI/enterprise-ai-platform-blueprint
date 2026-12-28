"""The gateway passes the tools on, and keeps the model's tool calls (adr/0005)."""

import asyncio
from collections.abc import AsyncGenerator, Sequence

import pytest

from eap_contracts import (
    Completion,
    Context,
    Message,
    ProviderError,
    StreamChunk,
    ToolCall,
    ToolSpec,
)
from eap_gateway import Gateway, GatewayConfig

CALL = ToolCall(id="call-1", name="tickets.search", arguments={"ticket_id": "T-1"})
TOOL = ToolSpec(name="tickets.search")


class Caller:
    """Asks for a tool call, or fails first; records the tools it was told about."""

    def __init__(self, name: str, fail: bool = False) -> None:
        self.name = name
        self.fail = fail
        self.told: list[tuple[ToolSpec, ...]] = []

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        self.told.append(tuple(tools))
        if self.fail:
            raise ProviderError("unavailable")
        return Completion(text="", tool_calls=(CALL,), finish_reason="tool_calls")

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        self.told.append(tuple(tools))
        if self.fail:
            raise ProviderError("unavailable")
        yield StreamChunk(tool_calls=(CALL,), finish_reason="tool_calls")
        yield StreamChunk(text="Done.")


class WholeOnly:
    name = "whole"

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        return Completion(text="", tool_calls=(CALL,), finish_reason="tool_calls")


def gateway(*providers: object) -> Gateway:
    names = ["first", "second"][: len(providers)]
    config = GatewayConfig.model_validate(
        {
            "default_route": "chat",
            "targets": {name: {"zone": "z", "timeout_ms": 5000} for name in names},
            "routes": {"chat": {"targets": names, "zones": ["z"], "tenants": ["acme"]}},
        }
    )
    return Gateway(config, dict(zip(names, providers, strict=True)))  # type: ignore[arg-type]


def request() -> Context:
    return Context(
        request_id="r1",
        tenant_id="acme",
        messages=[Message(role="user", content="Status of T-1?")],
        tools=(TOOL,),
    )


def stream(gate: Gateway) -> list[StreamChunk]:
    async def go() -> list[StreamChunk]:
        return [chunk async for chunk in gate.stream(request())]

    return asyncio.run(go())


def test_the_tools_reach_the_target_that_answers_after_a_fallback() -> None:
    first, second = Caller("first", fail=True), Caller("second")
    reply = asyncio.run(gateway(first, second).call(request()))
    assert reply.tool_calls == (CALL,)
    assert reply.finish_reason == "tool_calls"
    assert first.told == second.told == [(TOOL,)]


def test_a_stream_passes_the_tools_on_and_keeps_its_tool_calls() -> None:
    first, second = Caller("first", fail=True), Caller("second")
    chunks = stream(gateway(first, second))
    assert [chunk.tool_calls for chunk in chunks if chunk.tool_calls] == [(CALL,)]
    assert "".join(chunk.text for chunk in chunks) == "Done."
    assert first.told == second.told == [(TOOL,)]


class BreaksAfterACall(Caller):
    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        self.told.append(tuple(tools))
        yield StreamChunk(tool_calls=(CALL,))
        raise ProviderError("unavailable")


def test_a_tool_call_starts_the_reply_so_no_other_model_takes_over() -> None:
    # Two models' replies must not be mixed: once a tool call has come, a failure ends the
    # stream instead of falling back.
    first, second = BreaksAfterACall("first"), Caller("second")
    with pytest.raises(ProviderError):
        stream(gateway(first, second))
    assert second.told == []


def test_a_target_that_cannot_stream_keeps_its_tool_calls() -> None:
    chunks = stream(gateway(WholeOnly()))
    assert [chunk.tool_calls for chunk in chunks] == [(CALL,)]
