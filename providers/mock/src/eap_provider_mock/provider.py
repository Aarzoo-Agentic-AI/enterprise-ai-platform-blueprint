"""A predictable stand-in for a model: the same messages always give the same reply."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Sequence
from typing import Literal, get_args

from eap_contracts import Completion, Message, Usage

Scenario = Literal["normal", "pii", "unsafe", "altered", "error"]
"""What the mock does. `normal`: polite reply that repeats any placeholders correctly.
`pii`: reply with fake personal data. `unsafe`: reply with a marker for output guardrails.
`altered`: placeholders rewritten the way real models do (`<PERSON_1>` as `Person 1`).
`error`: raises, as an unavailable provider would."""

_MARKER = re.compile(r"\[mock:([a-z]+)\]")
_PLACEHOLDER = re.compile(r"<([A-Z]+(?:_[A-Z]+)*)_(\d+)>")


class MockProviderError(RuntimeError):
    """The simulated provider outage."""


class MockProvider:
    """Choose a scenario here, or per request with a marker such as `[mock:pii]`."""

    name: str = "mock"
    model: str = "mock-1"

    def __init__(self, scenario: Scenario = "normal", delay_ms: int = 0) -> None:
        self._scenario: Scenario = scenario
        self._delay_ms = delay_ms

    async def complete(self, messages: Sequence[Message]) -> Completion:
        if self._delay_ms:
            await asyncio.sleep(self._delay_ms / 1000)
        prompt = next((m.content for m in reversed(messages) if m.role == "user"), "")
        text = _reply(self._pick(prompt), prompt)
        return Completion(
            text=text,
            usage=Usage(
                input_tokens=sum(_count_tokens(m.content) for m in messages),
                output_tokens=_count_tokens(text),
                provider=self.name,
                model=self.model,
            ),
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
            return "MOCK_UNSAFE_CONTENT: this stands in for a harmful reply."
        case "error":
            raise MockProviderError("simulated outage")
        case "normal" | "altered":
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
