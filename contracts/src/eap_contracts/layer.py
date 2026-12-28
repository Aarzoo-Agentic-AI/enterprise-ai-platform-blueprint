"""The interface every layer implements. See adr/0002 and adr/0004."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Protocol, runtime_checkable

from eap_contracts.context import Context
from eap_contracts.decision import Decision
from eap_contracts.stages import FailMode, Stage


@runtime_checkable
class Layer(Protocol):
    """One step in the pipeline.

    `process` may be `async def` (preferred) or a plain `def`; the pipeline runs plain
    functions in a worker thread. The pipeline, not the layer, enforces `timeout_ms`
    and applies `fail_mode` when the layer raises or times out.
    """

    name: str
    stage: Stage
    fail_mode: FailMode
    timeout_ms: int

    def process(
        self, context: Context
    ) -> Awaitable[tuple[Context, Decision]] | tuple[Context, Decision]: ...


@runtime_checkable
class StreamingLayer(Layer, Protocol):
    """A `post` layer that can handle a streamed reply chunk by chunk.

    `post` layers that don't implement this get the full reply: the pipeline buffers
    the stream for them from that point on.

    `process_chunk` returns the text to pass on, which may be shorter than the chunk if
    the layer holds some back (for example, half of a placeholder token). `flush` is
    called once at the end of the stream and returns whatever is still held back.
    A `block` decision from either method stops the stream, and its text is not sent.

    Tool calls arrive whole, not in pieces. If the reply has some, `context.response` holds
    them, with empty content, when `flush` is called: check them there.

    Layers are shared between requests, so keep what is held back in
    `context.metadata[self.name]`, never on the layer itself. Change the context in place.
    """

    async def process_chunk(self, context: Context, chunk: str) -> tuple[str, Decision]: ...

    async def flush(self, context: Context) -> tuple[str, Decision]: ...


def supports_streaming(layer: Layer) -> bool:
    return isinstance(layer, StreamingLayer)
