"""The pipeline layers. `guardrails.input` checks a prompt before the model call;
`guardrails.output` checks the reply before the user sees it, also while it streams."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from eap_contracts import Context, Decision, FailMode, Message, Stage, ToolCall
from eap_guardrails.checks import Category, Part, Source
from eap_guardrails.config import (
    CheckFactory,
    DirectionConfig,
    OutputConfig,
    Selected,
    build_checks,
    load_config,
)
from eap_guardrails.schema import SCHEMA_MISMATCH, reply_matches

INPUT = "guardrails.input"
OUTPUT = "guardrails.output"
TEXT_TOO_LONG = "text_too_long"

Seen = set[tuple[Category, str]]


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

    The last `user` message is the user's; earlier ones and the replies are history. `tool`
    messages are tool results; other messages the server marks are documents.
    """
    last_user = max((n for n, m in enumerate(messages) if m.role == "user"), default=-1)
    parts = []
    for number, message in enumerate(messages):
        source: Source
        if message.role == "tool":
            source = "tool"
        elif number in documents:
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
    seen: Seen | None = None,
) -> set[Category]:
    """Run the checks in order; a block stops the rest. Records categories and scores only.

    With `seen`, a finding already in it isn't recorded again: windows of a stream overlap.
    """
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
            found.add(verdict.category)
            if seen is not None:
                if (verdict.category, verdict.label) in seen:
                    continue
                seen.add((verdict.category, verdict.label))
            context.add_finding(
                layer, kind=verdict.category, label=verdict.label, score=verdict.score
            )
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


class OutputLayer:
    """Checks the reply. Streams: check, then release.

    Text is held back until there are two windows of it (`window_chars` each). Then all of
    it is checked, and all but the last window is released. So a phrase of up to
    `window_chars` that starts in released text was checked whole, even if it was split
    across chunks. The user sees the first text after about two windows. If the request
    asks for a JSON schema, the whole reply is held back and checked at the end.

    Tool calls are checked too, as `tool_call` parts: whole, with the reply, and in a stream
    at `flush`, where the pipeline has put them on `context.response`. A reply with tool
    calls isn't the final answer, so the JSON schema isn't checked on it.
    """

    name: str = OUTPUT
    stage: Stage = "post"
    fail_mode: FailMode = "closed"

    def __init__(
        self,
        config: OutputConfig,
        custom: Mapping[str, CheckFactory] | None = None,
        max_chars: int = 100_000,
    ) -> None:
        self.timeout_ms: int = config.timeout_ms
        self._config = config
        self._checks = build_checks(config, "output", custom)
        self._max_chars = max_chars

    async def process(self, context: Context) -> tuple[Context, Decision]:
        if context.response is None:
            return context, Decision.allow()
        response = context.response
        return context, await self._check(context, response.content, None, response.tool_calls)

    async def process_chunk(self, context: Context, chunk: str) -> tuple[str, Decision]:
        # Kept in the context, not on the layer: layers are shared between requests.
        state = context.metadata.setdefault(self.name, _new_state())
        state["held"] += chunk
        state["length"] += len(chunk)
        if state["length"] > self._max_chars:
            context.metadata.pop(self.name)
            return "", Decision.block(TEXT_TOO_LONG)
        if _schema_name(context) is not None:
            return "", Decision.allow()
        window = self._config.window_chars
        if len(state["held"]) < 2 * window:
            return "", Decision.allow()
        decision = await self._held(context, state)
        if decision.blocks:
            context.metadata.pop(self.name)
            return "", decision
        # The last window stays held: a phrase that starts in the released text ends in
        # text that was checked with it.
        text, state["held"] = state["held"][:-window], state["held"][-window:]
        state["tail"] = _last(state["tail"] + text, window)
        return text, decision

    async def flush(self, context: Context) -> tuple[str, Decision]:
        state = context.metadata.pop(self.name, None) or _new_state()
        text = state["held"]
        calls = context.response.tool_calls if context.response is not None else ()
        if _schema_name(context) is not None:  # the whole reply was held back
            decision = await self._check(context, text, None, calls)
        else:
            decision = await self._held(context, state, calls)
        return ("", decision) if decision.blocks else (text, decision)

    async def _held(
        self, context: Context, state: dict[str, Any], calls: Sequence[ToolCall] = ()
    ) -> Decision:
        """Check the held text, after the end of the released text for context."""
        seen: Seen = {(category, label) for category, label in state["seen"]}
        decision = await self._check(context, state["tail"] + state["held"], seen, calls)
        state["seen"] = sorted(seen)
        return decision

    async def _check(
        self,
        context: Context,
        reply: str,
        seen: Seen | None,
        calls: Sequence[ToolCall] = (),
    ) -> Decision:
        parts = output_parts(context.messages, reply, calls)
        if any(len(part.text) > self._max_chars for part in parts):
            return Decision.block(TEXT_TOO_LONG)
        found = await run_checks(self._checks, parts, self._config, context, self.name, seen)
        schema = _schema_name(context)
        blocked = any(self._config.action(category) == "block" for category in found)
        if schema is not None and not blocked and not calls:
            if schema not in self._config.schemas:
                raise ValueError("metadata.guardrails.schema names a schema not in the config")
            if not reply_matches(reply, self._config.schemas[schema]):
                found.add(SCHEMA_MISMATCH)
                context.add_finding(self.name, kind=SCHEMA_MISMATCH, label=schema)
        return decide(found, self._config)


def output_parts(
    messages: Sequence[Message], reply: str, calls: Sequence[ToolCall] = ()
) -> list[Part]:
    """The reply, its tool calls' argument strings, and the `system` messages they must not
    repeat."""
    parts = [Part(source="system", text=m.content) for m in messages if m.role == "system"]
    parts.append(Part(source="reply", text=reply))
    parts.extend(Part(source="tool_call", text="\n".join(call.texts())) for call in calls)
    return parts


def load_layers(
    path: str | Path, checks: Mapping[str, CheckFactory] | None = None
) -> tuple[InputLayer | None, OutputLayer | None]:
    """Both layers from one file; None for a direction the file doesn't configure.

    `checks` registers your own check types, by the name the file uses for them.
    """
    config = load_config(path)
    return (
        InputLayer(config.input, checks, config.max_chars) if config.input else None,
        OutputLayer(config.output, checks, config.max_chars) if config.output else None,
    )


def _schema_name(context: Context) -> str | None:
    """The JSON schema the application's server asked for, by name."""
    settings: Any = context.metadata.get("guardrails", {})
    name = settings.get("schema") if isinstance(settings, dict) else 0
    if name is not None and not isinstance(name, str):
        raise ValueError("metadata.guardrails.schema must name a schema")
    return name


def _new_state() -> dict[str, Any]:
    # Plain values: the pipeline copies the context for every call.
    return {"held": "", "tail": "", "length": 0, "seen": []}


def _last(text: str, size: int) -> str:
    """The last `size` characters, without a cut word at the start: "Wi" cut to "i" could
    read as the word "i"."""
    end = text[-size:]
    if len(text) > size and _WORD.fullmatch(text[-size - 1]):
        return _CUT_WORD.sub("", end, count=1)
    return end


_WORD = re.compile(r"\w")
_CUT_WORD = re.compile(r"\A\w+")
