import asyncio
import json
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from typing import Any

import pytest

from eap_contracts import (
    Action,
    Completion,
    Context,
    Decision,
    FailMode,
    Layer,
    Message,
    ModelCall,
    ProviderError,
    Stage,
    StreamChunk,
    Usage,
)
from eap_pipeline import AuditLog, DirectCall, Pipeline, PipelineConfig, PipelineResult
from eap_provider_mock import MockProvider

BLOCK_MESSAGE = "This request can't be completed because it goes against a usage policy."


class FakeLayer:
    """A non-streaming layer that records the reply it saw."""

    def __init__(
        self,
        name: str,
        stage: Stage = "post",
        behaviour: Callable[[Context], Decision] = lambda context: Decision.allow(),
    ) -> None:
        self.name: str = name
        self.stage: Stage = stage
        self.fail_mode: FailMode = "closed"
        self.timeout_ms: int = 1000
        self.behaviour = behaviour
        self.runs = 0
        self.seen_reply: str | None = None
        self.seen_outcome: str | None = None

    async def process(self, context: Context) -> tuple[Context, Decision]:
        self.runs += 1
        self.seen_reply = context.response.content if context.response else None
        self.seen_outcome = context.outcome
        return context, self.behaviour(context)


class StreamLayer(FakeLayer):
    """Holds back the last `hold` characters. Blocks, fails, or hangs when it sees a word."""

    def __init__(
        self,
        name: str = "stream",
        hold: int = 0,
        block_on: str | None = None,
        fail_on: str | None = None,
        hang_on: str | None = None,
        fail_mode: FailMode = "closed",
        replace: tuple[str, str] | None = None,
    ) -> None:
        super().__init__(name)
        self.hold = hold
        self.block_on, self.fail_on, self.hang_on = block_on, fail_on, hang_on
        self.fail_mode = fail_mode
        self.replace = replace
        self.chunks: list[str] = []
        self.timeout_ms = 50

    async def process_chunk(self, context: Context, chunk: str) -> tuple[str, Decision]:
        self.chunks.append(chunk)
        text = context.metadata.get(self.name, "") + chunk
        # Changed before any failure, to show that a failed call leaves nothing behind.
        context.metadata[self.name] = "half changed"
        if self.hang_on and self.hang_on in text:
            await asyncio.sleep(5)
        if self.fail_on and self.fail_on in text:
            raise RuntimeError("secret reply text")
        if self.block_on and self.block_on in text:
            return text, Decision.block("unsafe")
        changed = False
        if self.replace and self.replace[0] in text:
            text, changed = text.replace(*self.replace), True
        cut = max(len(text) - self.hold, 0)
        context.metadata[self.name] = text[cut:]
        return text[:cut], Decision.transform("replaced") if changed else Decision.allow()

    async def flush(self, context: Context) -> tuple[str, Decision]:
        return context.metadata.pop(self.name, ""), Decision.allow()


class ScriptedCall:
    """Streams the given pieces; an exception in the list is raised."""

    name: str = "gateway"

    def __init__(self, *pieces: str | Exception, delay_s: float = 0) -> None:
        self.pieces = pieces
        self.delay_s = delay_s
        self.read = 0
        self.closed = False

    async def call(self, context: Context) -> Completion:
        raise NotImplementedError

    async def stream(self, context: Context) -> AsyncGenerator[StreamChunk, None]:
        try:
            for piece in self.pieces:
                await asyncio.sleep(self.delay_s)
                if isinstance(piece, Exception):
                    raise piece
                self.read += 1
                yield StreamChunk(text=piece, usage=Usage(output_tokens=self.read))
        finally:
            self.closed = True


class WholeCall:
    """A call step that can't stream."""

    name: str = "gateway"

    async def call(self, context: Context) -> Completion:
        return Completion(text="whole reply", usage=Usage(output_tokens=3))


def make_context(text: str = "Hello") -> Context:
    return Context(
        request_id="req-1", tenant_id="acme", messages=[Message(role="user", content=text)]
    )


def make_pipeline(*layers: Layer, call: ModelCall | None = None, **settings: Any) -> Pipeline:
    stages: dict[str, list[str]] = {"pre": [], "post": [], "finally": []}
    for layer in layers:
        stages[layer.stage].append(layer.name)
    config = PipelineConfig.model_validate({"call": "gateway", **stages, **settings})
    return Pipeline(config, layers, call or DirectCall(MockProvider()))


def stream(
    *layers: Layer, text: str = "Hello", stop_after: int | None = None, **options: Any
) -> tuple[list[str], PipelineResult]:
    """Run a stream; with `stop_after`, the client leaves after that many pieces."""

    async def scenario() -> tuple[list[str], PipelineResult]:
        pieces: list[str] = []
        async with make_pipeline(*layers, **options).stream(make_context(text)) as reply:
            if stop_after != 0:
                async for piece in reply:
                    pieces.append(piece)
                    if len(pieces) == stop_after:
                        break
        return pieces, reply.result

    return asyncio.run(scenario())


# --- Allowed streams


def test_reply_arrives_in_pieces_and_finally_runs() -> None:
    last = FakeLayer("f", "finally")
    pieces, result = stream(StreamLayer(), last)
    assert len(pieces) > 1
    assert "".join(pieces) == result.reply == "Thanks, I received your message."
    assert (result.outcome, result.status) == ("allowed", 200)
    assert (last.seen_reply, last.seen_outcome) == (result.reply, "allowed")
    assert result.context.stream
    assert result.context.usage.provider == "mock"


def test_streamed_and_whole_replies_are_the_same() -> None:
    text = "I'm <PERSON_1>"
    _, streamed = stream(text=text)
    whole = asyncio.run(make_pipeline().run(make_context(text)))
    assert streamed.reply == whole.reply
    assert streamed.context.usage == whole.context.usage


def test_held_back_text_is_not_lost() -> None:
    pieces, result = stream(StreamLayer(hold=8))
    assert "".join(pieces) == result.reply == "Thanks, I received your message."


def test_a_placeholder_split_across_pieces_is_restored() -> None:
    layer = StreamLayer(hold=9, replace=("<PERSON_1>", "Jane"))
    pieces, result = stream(layer, call=ScriptedCall("Hi <PER", "SON", "_1>, hello"))
    assert "".join(pieces) == "Hi Jane, hello"
    assert result.context.trace[0].action is Action.TRANSFORM


def test_flushed_text_passes_through_the_layers_after_it() -> None:
    first, second = StreamLayer("first", hold=4), StreamLayer("second", replace=("end!", "END"))
    pieces, _ = stream(first, second, call=ScriptedCall("the end!"))
    assert "".join(pieces) == "the END"


def test_each_layer_has_one_trace_entry_per_stream() -> None:
    _, result = stream(StreamLayer("a"), StreamLayer("b"), FakeLayer("f", "finally"))
    assert [step.layer for step in result.context.trace] == ["a", "b", "f"]


def test_a_call_that_cannot_stream_gives_one_piece() -> None:
    pieces, result = stream(call=WholeCall())
    assert pieces == ["whole reply"]
    assert result.context.usage.output_tokens == 3


def test_an_empty_reply_is_allowed() -> None:
    pieces, result = stream(call=ScriptedCall())
    assert (pieces, result.outcome, result.reply) == ([], "allowed", "")


# --- Buffering


def test_the_reply_is_buffered_from_the_first_non_streaming_layer() -> None:
    first, whole, third = StreamLayer("a", hold=5), FakeLayer("whole"), StreamLayer("c")
    pieces, result = stream(first, whole, third)
    assert pieces == ["Thanks, I received your message."]
    assert len(first.chunks) > 1
    assert (whole.runs, whole.seen_reply) == (1, result.reply)
    assert (third.runs, third.chunks) == (1, [])


def test_a_block_by_a_buffered_layer_sends_none_of_the_reply() -> None:
    whole = FakeLayer("whole", behaviour=lambda c: Decision.block("bad_schema"))
    pieces, result = stream(StreamLayer(), whole)
    assert pieces == [BLOCK_MESSAGE]
    assert result.status == 403


# --- Blocks


def test_pre_block_never_calls_the_model() -> None:
    call = ScriptedCall("a")
    blocker = FakeLayer("blocker", "pre", lambda c: Decision.block("no"))
    pieces, result = stream(blocker, FakeLayer("f", "finally"), call=call)
    assert (pieces, result.outcome, call.read) == ([BLOCK_MESSAGE], "blocked", 0)
    assert [step.layer for step in result.context.trace] == ["blocker", "f"]


def test_a_block_stops_the_stream_and_the_model() -> None:
    call = ScriptedCall("safe ", "BAD ", "never read")
    last = FakeLayer("f", "finally")
    pieces, result = stream(StreamLayer(block_on="BAD"), last, call=call)
    assert pieces == ["safe ", "\n\n" + BLOCK_MESSAGE]
    assert (result.outcome, result.status, result.reply) == ("blocked", 403, BLOCK_MESSAGE)
    assert (call.read, call.closed) == (2, True)
    assert (last.runs, last.seen_outcome) == (1, "blocked")
    assert result.context.usage.output_tokens == 2  # what was used up to the block


def test_the_model_is_stopped_before_finally_runs() -> None:
    call = ScriptedCall("BAD ", "never read")
    closed: list[bool] = []

    def note(context: Context) -> Decision:
        closed.append(call.closed)
        return Decision.allow()

    stream(StreamLayer(block_on="BAD"), FakeLayer("f", "finally", note), call=call)
    assert closed == [True]


def test_a_block_split_across_pieces_is_caught_before_it_is_sent() -> None:
    call = ScriptedCall("say B", "A", "D now")
    pieces, _ = stream(StreamLayer(hold=2, block_on="BAD"), call=call)
    assert "B" not in "".join(pieces).replace(BLOCK_MESSAGE, "")


def test_a_block_on_flush_stops_the_stream() -> None:
    class BlockOnFlush(StreamLayer):
        async def flush(self, context: Context) -> tuple[str, Decision]:
            return "held", Decision.block("unsafe")

    pieces, result = stream(BlockOnFlush(hold=100))
    assert (pieces, result.outcome) == ([BLOCK_MESSAGE], "blocked")


# --- Failing layers


@pytest.mark.parametrize(
    ("trouble", "reason"), [("fail_on", "layer_error"), ("hang_on", "layer_timeout")]
)
def test_fail_closed_stops_the_stream(trouble: str, reason: str) -> None:
    layer = StreamLayer(**{trouble: "two"})  # type: ignore[arg-type]
    pieces, result = stream(layer, call=ScriptedCall("one ", "two ", "three"))
    assert pieces == ["one ", "\n\n" + BLOCK_MESSAGE]
    step = result.context.trace[0]
    assert (step.action, step.reasons, step.failed) == (Action.BLOCK, (reason,), True)


@pytest.mark.parametrize(
    ("trouble", "reason"), [("fail_on", "layer_error"), ("hang_on", "layer_timeout")]
)
def test_fail_open_loses_no_text_and_skips_the_layer(trouble: str, reason: str) -> None:
    layer = StreamLayer(hold=2, fail_mode="open", **{trouble: "two"})  # type: ignore[arg-type]
    pieces, result = stream(layer, call=ScriptedCall("one ", "two ", "three"))
    assert "".join(pieces) == result.reply == "one two three"
    assert layer.chunks == ["one ", "two "]  # not called again
    step = result.context.trace[0]
    assert (step.action, step.reasons, step.failed) == (Action.FLAG, (reason,), True)


def test_failures_are_logged_without_the_exception_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stream(StreamLayer(fail_on="Thanks"))
    assert "RuntimeError" in caplog.text
    assert "secret reply text" not in caplog.text


def test_a_wrong_return_value_is_a_layer_error() -> None:
    class Wrong(StreamLayer):
        async def process_chunk(self, context: Context, chunk: str) -> Any:
            return chunk

    _, result = stream(Wrong())
    assert (result.outcome, result.context.trace[0].reasons) == ("blocked", ("layer_error",))


# --- Model failures


def test_model_error_partway() -> None:
    last = FakeLayer("f", "finally")
    call = ScriptedCall("partial ", RuntimeError("outage"))
    pieces, result = stream(StreamLayer(hold=3), last, call=call)
    assert pieces[-1].endswith("Please try again later.")
    assert (result.outcome, result.status, result.error) == ("error", 502, "model_error")
    assert last.seen_outcome == "error"


def test_a_refusal_partway_is_a_block() -> None:
    call = ScriptedCall("partial ", ProviderError("refused"))
    pieces, result = stream(StreamLayer(hold=3), call=call)
    assert pieces[-1].endswith(result.reply) and "try again" not in pieces[-1]
    assert (result.outcome, result.status, result.error) == ("blocked", 403, "model_refused")


def test_model_error_before_the_first_piece() -> None:
    pieces, result = stream(StreamLayer(), text="[mock:error]")
    assert (len(pieces), result.error) == (1, "model_error")


def test_model_timeout_covers_the_whole_stream() -> None:
    call = ScriptedCall(*["x"] * 100, delay_s=0.02)
    _, result = stream(call=call, call_timeout_ms=150)
    assert (result.error, call.closed) == ("model_timeout", True)
    assert 0 < call.read < 100


def test_a_slow_client_does_not_use_up_the_model_time() -> None:
    async def scenario() -> PipelineResult:
        call = ScriptedCall("a", "b", "c")
        async with make_pipeline(call=call, call_timeout_ms=100).stream(make_context()) as reply:
            async for _ in reply:
                await asyncio.sleep(0.08)
        return reply.result

    assert asyncio.run(scenario()).outcome == "allowed"


# --- The client leaves early


@pytest.mark.parametrize("stop_after", [0, 1])
def test_finally_runs_when_the_client_leaves(stop_after: int) -> None:
    call = ScriptedCall("one ", "two ", "three")
    last = FakeLayer("f", "finally")
    _, result = stream(StreamLayer(), last, call=call, stop_after=stop_after)
    assert (last.runs, last.seen_outcome) == (1, "error")
    assert (result.outcome, result.error) == ("error", "cancelled")
    assert call.closed is (stop_after == 1)


def test_finally_runs_when_the_task_is_cancelled() -> None:
    call = ScriptedCall("one ", "two ", delay_s=5)
    last = FakeLayer("f", "finally")

    async def scenario() -> None:
        async def client() -> None:
            async with make_pipeline(last, call=call).stream(make_context()) as reply:
                async for _ in reply:
                    pass

        task = asyncio.create_task(client())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert (last.runs, last.seen_outcome, call.closed) == (1, "error", True)


def test_finally_completes_when_cancelled_while_it_runs() -> None:
    class SlowLayer(FakeLayer):
        async def process(self, context: Context) -> tuple[Context, Decision]:
            await asyncio.sleep(0.2)
            return await super().process(context)

    first, last = SlowLayer("f1", "finally"), FakeLayer("f2", "finally")

    async def scenario() -> None:
        async def client() -> None:
            async with make_pipeline(first, last).stream(make_context()) as reply:
                async for _ in reply:
                    pass

        task = asyncio.create_task(client())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert (first.runs, last.runs, last.seen_outcome) == (1, 1, "allowed")


def test_concurrent_streams_do_not_mix() -> None:
    pipeline = make_pipeline(StreamLayer(hold=5))

    async def client(number: int) -> str:
        async with pipeline.stream(make_context(f"<USER_{number}>")) as reply:
            return "".join([piece async for piece in reply])

    async def scenario() -> list[str]:
        return await asyncio.gather(*(client(number) for number in range(20)))

    for number, text in enumerate(asyncio.run(scenario())):
        assert text == f"Thanks, I will use <USER_{number}>."


# --- Audit and misuse


def test_audit_line_shows_a_stream_that_was_cut_short(tmp_path: Path) -> None:
    file = tmp_path / "audit.jsonl"
    stream(StreamLayer(hold=10), AuditLog(file), text="[mock:pii]")
    stream(StreamLayer(block_on="Jane"), AuditLog(file), text="[mock:pii]")
    text = file.read_text(encoding="utf-8")
    assert "Jane" not in text and "555-0100" not in text
    full, cut = (json.loads(line) for line in text.splitlines())
    assert (full["outcome"], full["stream_complete"]) == ("allowed", True)
    assert (cut["outcome"], cut["stream_complete"]) == ("blocked", False)
    assert cut["tokens"]["input"] > 0


def test_misuse_is_reported() -> None:
    async def scenario() -> None:
        reply = make_pipeline().stream(make_context())
        with pytest.raises(RuntimeError, match="async with"):
            aiter(reply)
        with pytest.raises(RuntimeError, match="after"):
            _ = reply.result
        async with reply:
            pass
        with pytest.raises(RuntimeError, match="only once"):
            async with reply:
                pass

    asyncio.run(scenario())


# --- What a caller can see while it streams


class ChunkCall:
    name: str = "gateway"

    def __init__(self, *chunks: StreamChunk) -> None:
        self.chunks = chunks

    async def call(self, context: Context) -> Completion:
        return Completion(text="whole", finish_reason="length")

    async def stream(self, context: Context) -> AsyncGenerator[StreamChunk, None]:
        for chunk in self.chunks:
            yield chunk


class CutOffCall:
    name: str = "gateway"

    async def call(self, context: Context) -> Completion:
        return Completion(text="whole", finish_reason="length")


def outcomes(call: ModelCall, *post: Layer) -> tuple[list[tuple[str, str | None]], PipelineResult]:
    """Each text with the outcome at that moment, and the result."""
    config = PipelineConfig.model_validate(
        {"call": "gateway", "post": [layer.name for layer in post]}
    )
    context = Context(
        request_id="r", tenant_id="t", messages=[Message(role="user", content="Hello")]
    )

    async def go() -> tuple[list[tuple[str, str | None]], PipelineResult]:
        async with Pipeline(config, post, call).stream(context) as stream:
            seen: list[tuple[str, str | None]] = []
            async for text in stream:
                seen.append((text, stream.outcome))
        return seen, stream.result

    return asyncio.run(go())


def test_the_outcome_tells_the_configured_message_from_the_reply() -> None:
    seen, _ = outcomes(ScriptedCall("a", "b"))
    assert [outcome for _, outcome in seen] == [None, None]
    seen, _ = outcomes(ScriptedCall("a", "BAD"), StreamLayer(block_on="BAD"))
    assert [outcome for _, outcome in seen] == [None, "blocked"]
    seen, _ = outcomes(ScriptedCall("a", RuntimeError()))
    assert [outcome for _, outcome in seen] == [None, "error"]
    seen, _ = outcomes(
        ScriptedCall("a"), FakeLayer("late", behaviour=lambda c: Decision.block("x"))
    )
    assert seen == [(BLOCK_MESSAGE, "blocked")]


@pytest.mark.parametrize(
    ("call", "reason"),
    [
        (ChunkCall(StreamChunk(text="a"), StreamChunk(finish_reason="length")), "length"),
        (ChunkCall(StreamChunk(text="a", finish_reason="length"), StreamChunk()), "length"),
        (ChunkCall(StreamChunk(text="a", finish_reason="stop")), "stop"),
        (ChunkCall(StreamChunk(text="a")), "stop"),
        (ChunkCall(), "stop"),
        (CutOffCall(), "length"),
    ],
)
def test_the_finish_reason_of_a_stream(call: ModelCall, reason: str) -> None:
    assert outcomes(call)[1].context.finish_reason == reason


def test_a_stream_that_breaks_has_no_finish_reason() -> None:
    assert outcomes(ScriptedCall("a", RuntimeError()))[1].context.finish_reason is None
