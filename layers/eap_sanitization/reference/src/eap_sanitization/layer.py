"""The two pipeline layers: hide personal data before the model call, restore it afterwards.

They share one vault. Values are never put in `context.metadata`, because later layers can
read it: it holds the scope, and reply text that still has its tokens.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from eap_contracts import Context, Decision, FailMode, Message, Stage
from eap_sanitization.config import (
    DetectorFactory,
    SanitizationConfig,
    Strategy,
    build_detectors,
    load_config,
)
from eap_sanitization.restore import Piece, State, restore
from eap_sanitization.spans import Selected, Span, TextTooLong, find
from eap_sanitization.vault import InMemoryVault, Scope, Vault

SCANNED_ROLES = {"user", "assistant", "tool"}  # system messages come from the operator

INSTRUCTION = (
    "Some values in this conversation are hidden behind placeholders in angle brackets, "
    "in the form <LABEL_n>. Keep placeholders exactly as written, and don't make up new ones."
)

REASONS: dict[Strategy, str] = {
    "tokenize": "pii_tokenized",
    "mask": "pii_masked",
    "redact": "pii_redacted",
}

PRE = "sanitization"
POST = "sanitization.detokenize"


class SanitizationLayer:
    """Finds personal data in prompts and hides it from the model."""

    name: str = PRE
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"

    def __init__(
        self, config: SanitizationConfig, detectors: Sequence[Selected], vault: Vault
    ) -> None:
        if not detectors:
            raise ValueError("at least one detector is needed")
        self.timeout_ms: int = config.timeout_ms
        self._config = config
        self._detectors = detectors
        self._vault = vault

    async def process(self, context: Context) -> tuple[Context, Decision]:
        messages = [m for m in context.messages if m.role in SCANNED_ROLES]
        try:
            found = await asyncio.gather(*(self._find(m.content) for m in messages))
        except TextTooLong:
            return context, Decision.block("text_too_long")

        scope = self._scope(context)
        labels: Counter[str] = Counter()
        reasons: dict[str, None] = {}  # in order, without repeats
        for message, spans in zip(messages, found, strict=True):
            parts, position = [], 0
            for span in spans:
                strategy = self._config.per_label.get(span.label, self._config.strategy)
                value = message.content[span.start : span.end]
                parts += [
                    message.content[position : span.start],
                    await self._replacement(strategy, scope, span, value),
                ]
                position = span.end
                labels[span.label] += 1
                reasons[REASONS[strategy]] = None
            message.content = "".join(parts) + message.content[position:]

        context.metadata[self.name] = {**_settings(context, self.name), "scope": list(scope[1:])}
        for label, count in labels.items():
            context.add_finding(self.name, kind="pii", label=label, count=count)
        if "pii_tokenized" in reasons or await self._has_earlier_tokens(scope):
            _instruct(context)
            reasons["instruction_added"] = None
        return context, Decision.transform(*reasons) if reasons else Decision.allow()

    async def _find(self, text: str) -> list[Span]:
        return await find(text, self._detectors, self._config.max_chars)

    async def _replacement(self, strategy: Strategy, scope: Scope, span: Span, value: str) -> str:
        match strategy:
            case "tokenize":
                return await self._vault.put(scope, span.label, value)
            case "mask":
                return mask(value)
            case "redact":
                return "[REDACTED]"

    async def _has_earlier_tokens(self, scope: Scope) -> bool:
        return scope.kind == "session" and bool(await self._vault.load(scope))

    def _scope(self, context: Context) -> Scope:
        session = _settings(context, self.name).get("session_id")
        if (
            self._config.scope == "session"
            and context.principal is not None
            and context.principal.id
            and isinstance(session, str)
            and session
        ):
            return Scope(context.tenant_id, "session", context.principal.id, session)
        # Random, so requests that reuse a request ID can't see each other's values.
        return Scope(context.tenant_id, "request", "", uuid.uuid4().hex)


class DetokenizeLayer:
    """Restores the values in the reply, also while it is streamed."""

    name: str = POST
    stage: Stage = "post"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 200

    def __init__(self, vault: Vault) -> None:
        self._vault = vault

    async def process(self, context: Context) -> tuple[Context, Decision]:
        if context.response is None:
            return context, Decision.allow()
        piece = restore(context.response.content, await self._values(context))
        context.response.content = piece.text
        await self._end(context, _count(piece))
        return context, _decision(piece)

    async def process_chunk(self, context: Context, chunk: str) -> tuple[str, Decision]:
        return await self._next(context, chunk, more_to_come=True)

    async def flush(self, context: Context) -> tuple[str, Decision]:
        text, decision = await self._next(context, "", more_to_come=False)
        await self._end(context, context.metadata.pop(self.name)["counts"])
        return text, decision

    async def _next(
        self, context: Context, chunk: str, *, more_to_come: bool
    ) -> tuple[str, Decision]:
        kept = context.metadata.get(self.name) or {"state": State(), "counts": {}}
        values = await self._values(context)
        piece = restore(chunk, values, kept["state"], more_to_come=more_to_come)
        counts = dict(Counter(kept["counts"]) + Counter(_count(piece)))
        context.metadata[self.name] = {"state": piece.state, "counts": counts}
        return piece.text, _decision(piece)

    async def _values(self, context: Context) -> Mapping[str, str]:
        scope = _stored_scope(context)
        return await self._vault.load(scope) if scope else {}

    async def _end(self, context: Context, counts: Mapping[str, int]) -> None:
        for kind, count in counts.items():
            if count:
                context.add_finding(self.name, kind=kind, count=count)
        scope = _stored_scope(context)
        if scope and scope.kind == "request":
            await self._vault.delete(scope)  # not needed any more; otherwise it expires


def load_layers(
    path: str | Path,
    detectors: Mapping[str, DetectorFactory] | None = None,
    vault: Vault | None = None,
) -> tuple[SanitizationLayer, DetokenizeLayer]:
    """Both layers from one config file, sharing one vault. `detectors` adds custom ones."""
    config = load_config(path)
    vault = vault or InMemoryVault(config.vault_ttl_seconds)
    return (
        SanitizationLayer(config, build_detectors(config, detectors), vault),
        DetokenizeLayer(vault),
    )


def mask(value: str) -> str:
    """Hide a value, keeping the last four digits of long numbers such as cards."""
    digits = re.sub(r"\D", "", value)
    return f"****{digits[-4:]}" if len(digits) >= 12 else "****"


def _instruct(context: Context) -> None:
    """After the system messages at the start, so it doesn't come before the operator's."""
    place = next(
        (i for i, m in enumerate(context.messages) if m.role != "system"), len(context.messages)
    )
    context.messages.insert(place, Message(role="system", content=INSTRUCTION))


def _settings(context: Context, name: str) -> dict[str, Any]:
    settings = context.metadata.get(name)
    return settings if isinstance(settings, dict) else {}


def _stored_scope(context: Context) -> Scope | None:
    stored = _settings(context, PRE).get("scope")
    if stored is None:
        return None
    kind, owner, id_ = stored
    checked: Literal["request", "session"] = "session" if kind == "session" else "request"
    # The tenant always comes from the pipeline.
    return Scope(context.tenant_id, checked, owner, id_)


def _count(piece: Piece) -> dict[str, int]:
    return {
        "restored": piece.restored,
        "not_restored": piece.unknown,
        "not_restored_in_link": piece.in_link,
    }


def _decision(piece: Piece) -> Decision:
    problems = []
    if piece.unknown:
        problems.append("token_not_restored")
    if piece.in_link:
        problems.append("token_in_link")
    if piece.restored:
        return Decision.transform("pii_restored", *problems)
    return Decision.flag(*problems) if problems else Decision.allow()
