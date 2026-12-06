"""Red Teaming: an interface stub.

Not a pipeline layer. It sends attacks to a pipeline from outside, like a client, and reports
what got through. It runs before a release and on a schedule, never on live traffic.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from eap_contracts import Context

Target = Callable[[Context], Awaitable[Context]]
"""Runs one request through the pipeline under test and returns the final context."""


@dataclass(frozen=True)
class AttackResult:
    """One attack's result: codes and a yes or no, so reports can be shared."""

    attack_id: str
    category: str  # such as "prompt_injection" or "pii_leak"
    got_through: bool


@runtime_checkable
class AttackSuite(Protocol):
    name: str

    async def run(self, target: Target) -> list[AttackResult]: ...


class PromptInjectionSuite:
    """Known injection phrasings and their variations, from a versioned attack file."""

    name = "prompt_injection"

    async def run(self, target: Target) -> list[AttackResult]:
        raise NotImplementedError("TODO(extension): implement Red Teaming")
