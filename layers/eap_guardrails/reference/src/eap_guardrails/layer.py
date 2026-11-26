"""The pipeline layers. `guardrails.input` checks a prompt before the model call."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from typing import Any

from eap_contracts import Context, Decision, FailMode, Message, Stage
from eap_guardrails.checks import Category, Part, Source
from eap_guardrails.config import CheckFactory, DirectionConfig, Selected, build_checks

INPUT = "guardrails.input"
TEXT_TOO_LONG = "text_too_long"


class CheckFailed(RuntimeError):
    """A check timed out. The pipeline then applies the layer's fail mode."""


class InputLayer:
    """Checks the prompt for injection, jailbreaks, and denied topics."""

    name: str = INPUT
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"

    def __init__(
        self,
        config: DirectionConfig,
        custom: Mapping[str, CheckFactory] | None = None,
        max_chars: int = 100_000,
    ) -> None:
        self.timeout_ms: int = config.timeout_ms
        self._config = config
        self._checks = build_checks(config, "input", custom)
        self._max_chars = max_chars

    async def process(self, context: Context) -> tuple[Context, Decision]:
        parts = input_parts(context.messages, _documents(context))
        if any(len(part.text) > self._max_chars for part in parts):
            return context, Decision.block(TEXT_TOO_LONG)
        found = await run_checks(self._checks, parts, self._config, context, self.name)
        return context, decide(found, self._config)


def input_parts(messages: Sequence[Message], documents: set[int]) -> list[Part]:
    """The text of each message with its source. `system` messages are the operator's: skipped.

    The last `user` message is the user's; earlier ones and the replies are history. Messages
    the server marks as documents, and `tool` results, are documents.
    """
    last_user = max((n for n, m in enumerate(messages) if m.role == "user"), default=-1)
    parts = []
    for number, message in enumerate(messages):
        source: Source
        if number in documents or message.role == "tool":
            source = "document"
        elif message.role == "system":
            continue
        else:
            source = "user" if number == last_user else "history"
        parts.append(Part(source=source, text=message.content))
    return parts


async def run_checks(
    checks: Sequence[Selected],
    parts: Sequence[Part],
    config: DirectionConfig,
    context: Context,
    layer: str,
) -> set[Category]:
    """Run the checks in order; a block stops the rest. Records categories and scores only."""
    found: set[Category] = set()
    for selected in checks:
        timeout = selected.timeout_ms / 1000 if selected.timeout_ms else None
        try:
            async with asyncio.timeout(timeout):
                verdicts = await selected.check.check(parts)
        except TimeoutError:
            raise CheckFailed(f"{selected.name} timed out") from None
        for verdict in verdicts:
            if verdict.score < selected.threshold:
                continue
            context.add_finding(
                layer, kind=verdict.category, label=verdict.label, score=verdict.score
            )
            found.add(verdict.category)
        if any(config.action(category) == "block" for category in found):
            break
    return found


def decide(found: set[Category], config: DirectionConfig) -> Decision:
    blocked = sorted(category for category in found if config.action(category) == "block")
    if blocked:
        return Decision.block(*blocked)
    if found:
        return Decision.flag(*sorted(found))
    return Decision.allow()


def _documents(context: Context) -> set[int]:
    """Message numbers the application's server marked as documents."""
    settings: Any = context.metadata.get("guardrails", {})
    marked = settings.get("documents", []) if isinstance(settings, dict) else None
    if not isinstance(marked, list) or not all(
        isinstance(n, int) and not isinstance(n, bool) and 0 <= n < len(context.messages)
        for n in marked
    ):
        raise ValueError("metadata.guardrails.documents must list message numbers")
    return set(marked)
