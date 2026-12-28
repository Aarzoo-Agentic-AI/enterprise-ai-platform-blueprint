"""Tool calls through the pipeline (adr/0005): whole and streamed, allowed and blocked."""

import asyncio
from collections.abc import AsyncGenerator, Sequence

from eap_contracts import (
    Completion,
    Context,
    Decision,
    FailMode,
    Message,
    Stage,
    StreamChunk,
    ToolCall,
    ToolSpec,
)
from eap_pipeline import DirectCall, Pipeline, PipelineConfig, PipelineResult

CALL = ToolCall(id="call-1", name="tickets.search", arguments={"ticket_id": "T-1"})
TOOL = ToolSpec(name="tickets.search", description="Finds a ticket by its ID.")


class ToolModel:
    """Says a few words, then asks for a tool call; records the tools it was told about."""

    name: str = "tool-model"

    def __init__(self) -> None:
        self.told: list[tuple[ToolSpec, ...]] = []

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        self.told.append(tuple(tools))
        return Completion(text="Looking.", tool_calls=(CALL,), finish_reason="tool_calls")

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        self.told.append(tuple(tools))
        yield StreamChunk(text="Look")
        yield StreamChunk(text="ing.")
        yield StreamChunk(tool_calls=(CALL,), finish_reason="tool_calls")


class WholeOnly:
    """A provider that can't stream: the pipeline streams its reply as one piece."""

    name: str = "whole"

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        return Completion(text="", tool_calls=(CALL,), finish_reason="tool_calls")


class Post:
    """A streaming `post` layer that records what it sees, and can block at `flush`."""

    stage: Stage = "post"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 1000

    def __init__(self, name: str = "post", block_tool_calls: bool = False) -> None:
        self.name = name
        self.block_tool_calls = block_tool_calls
        self.at_chunks: list[tuple[ToolCall, ...]] = []
        self.at_flush: tuple[ToolCall, ...] | None = None
        self.at_process: tuple[ToolCall, ...] | None = None

    async def process(self, context: Context) -> tuple[Context, Decision]:
        self.at_process = context.response.tool_calls if context.response else ()
        return context, self._decide(self.at_process)

    async def process_chunk(self, context: Context, chunk: str) -> tuple[str, Decision]:
        self.at_chunks.append(context.response.tool_calls if context.response else ())
        return chunk, Decision.allow()

    async def flush(self, context: Context) -> tuple[str, Decision]:
        self.at_flush = context.response.tool_calls if context.response else ()
        return "", self._decide(self.at_flush)

    def _decide(self, calls: tuple[ToolCall, ...]) -> Decision:
        if self.block_tool_calls and calls:
            return Decision.block("tool_call_checked")
        return Decision.allow()


class Buffered:
    """A `post` layer that can't stream: it gets the whole reply."""

    name: str = "buffered"
    stage: Stage = "post"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 1000

    def __init__(self) -> None:
        self.seen: tuple[ToolCall, ...] | None = None

    async def process(self, context: Context) -> tuple[Context, Decision]:
        self.seen = context.response.tool_calls if context.response else ()
        return context, Decision.allow()


class BlockPre:
    name: str = "block"
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 1000

    async def process(self, context: Context) -> tuple[Context, Decision]:
        return context, Decision.block("no")


def pipeline(model: object, *layers: object) -> Pipeline:
    stages: dict[str, list[str]] = {"pre": [], "post": [], "finally": []}
    for layer in layers:
        stages[layer.stage].append(layer.name)  # type: ignore[attr-defined]
    config = PipelineConfig.model_validate({"call": "gateway", **stages})
    return Pipeline(config, layers, DirectCall(model))  # type: ignore[arg-type]


def request() -> Context:
    return Context(
        request_id="req-1",
        tenant_id="acme",
        messages=[Message(role="user", content="What is the status of T-1?")],
        tools=(TOOL,),
    )


def run(pipe: Pipeline) -> PipelineResult:
    return asyncio.run(pipe.run(request()))


def stream(pipe: Pipeline) -> tuple[list[str], PipelineResult]:
    async def scenario() -> tuple[list[str], PipelineResult]:
        async with pipe.stream(request()) as reply:
            pieces = [piece async for piece in reply]
        return pieces, reply.result

    return asyncio.run(scenario())


# --- Whole replies


def test_the_model_is_told_about_the_tools_and_the_caller_gets_its_calls() -> None:
    model = ToolModel()
    result = run(pipeline(model))
    assert model.told == [(TOOL,)]
    assert (result.outcome, result.reply, result.tool_calls) == ("allowed", "Looking.", (CALL,))
    assert result.context.response is not None
    assert result.context.response.tool_calls == (CALL,)
    assert result.context.finish_reason == "tool_calls"


def test_post_layers_see_the_tool_calls() -> None:
    post = Post()
    run(pipeline(ToolModel(), post))
    assert post.at_process == (CALL,)


def test_a_block_before_the_model_gives_no_tool_calls() -> None:
    model = ToolModel()
    result = run(pipeline(model, BlockPre()))
    assert (result.outcome, result.tool_calls, model.told) == ("blocked", (), [])


def test_a_block_after_the_model_gives_no_tool_calls() -> None:
    result = run(pipeline(ToolModel(), Post(block_tool_calls=True)))
    assert (result.outcome, result.tool_calls) == ("blocked", ())


# --- Streams


def test_a_stream_gives_the_text_and_then_the_tool_calls() -> None:
    model = ToolModel()
    pieces, result = stream(pipeline(model, Post()))
    assert "".join(pieces) == result.reply == "Looking."
    assert result.tool_calls == (CALL,)
    assert model.told == [(TOOL,)]
    assert result.context.response is not None
    assert result.context.response.tool_calls == (CALL,)
    assert result.context.finish_reason == "tool_calls"


def test_streaming_layers_check_the_whole_tool_calls_at_flush() -> None:
    post = Post()
    stream(pipeline(ToolModel(), post))
    assert post.at_chunks and all(calls == () for calls in post.at_chunks)
    assert post.at_flush == (CALL,)


def test_a_block_at_flush_gives_no_tool_calls() -> None:
    pieces, result = stream(pipeline(ToolModel(), Post(block_tool_calls=True)))
    assert (result.outcome, result.tool_calls) == ("blocked", ())


def test_layers_after_the_streaming_ones_get_the_tool_calls() -> None:
    buffered = Buffered()
    _, result = stream(pipeline(ToolModel(), Post(), buffered))
    assert buffered.seen == result.tool_calls == (CALL,)


def test_a_reply_that_cannot_stream_keeps_its_tool_calls() -> None:
    post = Post()
    pieces, result = stream(pipeline(WholeOnly(), post))
    assert (pieces, result.outcome, result.tool_calls) == ([], "allowed", (CALL,))
    assert post.at_flush == (CALL,)
