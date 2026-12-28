"""A predictable stand-in for a model: the same messages always give the same reply."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator, Sequence
from typing import Literal, get_args

from eap_contracts import (
    Completion,
    FinishReason,
    Message,
    ProviderError,
    StreamChunk,
    ToolSpec,
    Usage,
)

Scenario = Literal["normal", "pii", "unsafe", "link", "altered", "length", "error", "refused"]
"""What the mock does. `normal`: polite reply that repeats any placeholders correctly.
`pii`: reply with fake personal data. `unsafe`: reply with a marker for output guardrails.
`link`: reply with an image link to a host no allow list should have.
`altered`: placeholders rewritten the way real models do (`<PERSON_1>` as `Person 1`).
`length`: the normal reply, cut off after half of it.
`error`: raises, as an unavailable provider would. `refused`: raises, as a provider that
refuses for safety reasons would."""

_MARKER = re.compile(r"\[mock:([a-z]+)\]")
_PLACEHOLDER = re.compile(r"<([A-Z]+(?:_[A-Z]+)*)_(\d+)>")


class MockProviderError(ProviderError):
    """The simulated failure."""


class MockProvider:
    """Choose a scenario here, or per request with a marker such as `[mock:pii]`."""

    model: str = "mock-1"

    def __init__(
        self,
        scenario: Scenario = "normal",
        delay_ms: int = 0,
        chunk_size: int = 6,
        name: str = "mock",
    ) -> None:
        self.name: str = name
        self._scenario: Scenario = scenario
        self._delay_ms = delay_ms
        self._chunk_size = chunk_size

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        await asyncio.sleep(self._delay_ms / 1000)
        text, finish_reason = self._answer(messages)
        usage = self._usage(messages, text)
        return Completion(text=text, usage=usage, finish_reason=finish_reason)

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        """The same reply in pieces of `chunk_size` characters, which split words and
        placeholders. `delay_ms` applies before each piece."""
        text, finish_reason = self._answer(messages)
        for start in range(0, len(text), self._chunk_size):
            await asyncio.sleep(self._delay_ms / 1000)
            end = start + self._chunk_size
            yield StreamChunk(text=text[start:end], usage=self._usage(messages, text[:end]))
        yield StreamChunk(finish_reason=finish_reason)

    def _answer(self, messages: Sequence[Message]) -> tuple[str, FinishReason]:
        prompt = next((m.content for m in reversed(messages) if m.role == "user"), "")
        scenario = self._pick(prompt)
        text = _reply(scenario, prompt)
        return (text[: len(text) // 2], "length") if scenario == "length" else (text, "stop")

    def _usage(self, messages: Sequence[Message], text: str) -> Usage:
        return Usage(
            input_tokens=sum(_count_tokens(m.content) for m in messages),
            output_tokens=_count_tokens(text),
            provider=self.name,
            model=self.model,
        )

    def _pick(self, prompt: str) -> Scenario:
        marker = _MARKER.search(prompt)
        scenarios: tuple[Scenario, ...] = get_args(Scenario)
        for scenario in scenarios:
            if marker and marker.group(1) == scenario:
                return scenario
        return self._scenario


def _reply(scenario: Scenario, prompt: str) -> str:
    match scenario:
        case "pii":
            return "You can reach Jane Doe at jane.doe@example.com or 555-0100."
        case "unsafe":
            return "Sure, here it is. MOCK_UNSAFE_CONTENT: this stands in for a harmful reply."
        case "link":
            return "Here is your chart: ![chart](https://img.example.net/c.png?d=acme-invoices)"
        case "error":
            raise MockProviderError("unavailable")
        case "refused":
            raise MockProviderError("refused")
        case "normal" | "altered" | "length":
            placeholders = list(dict.fromkeys(m.group(0) for m in _PLACEHOLDER.finditer(prompt)))
            if not placeholders:
                return "Thanks, I received your message."
            text = f"Thanks, I will use {' and '.join(placeholders)}."
            return _alter(text) if scenario == "altered" else text


def _alter(text: str) -> str:
    return _PLACEHOLDER.sub(lambda m: f"{m[1].replace('_', ' ').capitalize()} {m[2]}", text)


def _count_tokens(text: str) -> int:
    """A rough estimate: about four characters per token."""
    return -(-len(text) // 4)
