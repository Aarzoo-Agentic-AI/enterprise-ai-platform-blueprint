"""Gemini: `generateContent`, which keeps no state.

A blocked prompt has a `blockReason`, and a blocked reply a finish reason such as `SAFETY`. The
key goes in a header, never in the address, where logs would show it.
"""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from eap_contracts import (
    Completion,
    FinishReason,
    Message,
    ProviderError,
    ProviderErrorKind,
    StreamChunk,
    ToolSpec,
    Usage,
)
from eap_provider_hosted.http import Vendor, VendorHttp, check_key, parse

GEMINI = Vendor("https://generativelanguage.googleapis.com/v1beta", "GEMINI_API_KEY")

# The model is part of the address, so it can't contain anything that changes the path.
_MODEL = re.compile(r"[a-z0-9][a-z0-9.\-]*")
_ROLES = {"user": "user", "assistant": "model"}

# A reply that is blocked, or stopped by a filter. Never fall back to another model.
_REFUSED = {
    "SAFETY",
    "RECITATION",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "IMAGE_SAFETY",
    "IMAGE_PROHIBITED_CONTENT",
    "IMAGE_RECITATION",
    "ESCALATION",
    "PUP_LIMITED_DISABLED",
}

# Errors inside a stream have no HTTP status, only a status name. Any other name counts as
# `invalid`, which never falls back to another model.
_STREAM_ERRORS: dict[str, ProviderErrorKind] = {
    "UNAVAILABLE": "unavailable",
    "INTERNAL": "unavailable",
    "DEADLINE_EXCEEDED": "unavailable",
    "RESOURCE_EXHAUSTED": "rate_limited",
}


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel)


class _Part(_Camel):
    text: str = ""
    thought: bool = False


class _Content(_Camel):
    parts: list[_Part] = []


class _Candidate(_Camel):
    content: _Content = _Content()
    finish_reason: str | None = None


class _Feedback(_Camel):
    block_reason: str | None = None


class _Tokens(_Camel):
    prompt_token_count: int = Field(default=0, ge=0)
    tool_use_prompt_token_count: int = Field(default=0, ge=0)
    candidates_token_count: int = Field(default=0, ge=0)
    thoughts_token_count: int = Field(default=0, ge=0)


class _Reply(_Camel):
    candidates: list[_Candidate] = []
    prompt_feedback: _Feedback | None = None
    usage_metadata: _Tokens | None = None
    error: Any = None


class GeminiProvider:
    """One Gemini model. Safe to share between concurrent requests."""

    def __init__(
        self,
        vendor: Vendor,
        key: str,
        *,
        name: str,
        model: str,
        max_output_tokens: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not _MODEL.fullmatch(model):
            raise ValueError(f"{name}: a Gemini model has only a-z, 0-9, '.' and '-'")
        self.name: str = name
        self.model: str = model
        self._options = {
            **vendor.options,
            "generationConfig": {"maxOutputTokens": max_output_tokens},
        }
        headers = {"x-goog-api-key": check_key(key, vendor.key_name)}
        self._http = VendorHttp(vendor.base_url, headers, transport)

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        path = f"/models/{self.model}:generateContent"
        reply = parse(_Reply, await self._http.post(path, self._body(messages, tools)))
        _check(reply)
        if not reply.candidates:
            raise ProviderError("invalid")  # no reply and no reason: it may be a block
        candidate = reply.candidates[0]
        finish_reason = _finish(candidate.finish_reason)
        return Completion(
            text=_text(candidate),
            usage=self._usage(reply.usage_metadata),
            finish_reason=finish_reason,
        )

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        path = f"/models/{self.model}:streamGenerateContent?alt=sse"
        finish_reason: FinishReason | None = None
        # The tokens come with the pieces, so a stream that is stopped early reports some.
        yield StreamChunk(usage=self._usage(None))
        async with aclosing(self._http.events(path, self._body(messages, tools))) as events:
            async for data in events:
                chunk = parse(_Reply, data)
                _check(chunk)
                for candidate in chunk.candidates[:1]:
                    if candidate.finish_reason is not None:
                        finish_reason = _finish(candidate.finish_reason)
                    if text := _text(candidate):
                        yield StreamChunk(text=text)
                if chunk.usage_metadata is not None:
                    yield StreamChunk(usage=self._usage(chunk.usage_metadata))
        # The stream has no end marker. Without a finish reason, it broke off.
        if finish_reason is None:
            raise ProviderError("unavailable")
        yield StreamChunk(finish_reason=finish_reason)

    async def aclose(self) -> None:
        await self._http.aclose()

    def _body(self, messages: Sequence[Message], tools: Sequence[ToolSpec]) -> dict[str, Any]:
        if tools or any(message.tool_calls for message in messages):
            raise ProviderError("invalid")  # tool calls aren't supported by this adapter yet
        lead = 0
        while lead < len(messages) and messages[lead].role == "system":
            lead += 1
        rest = messages[lead:]
        if any(message.role not in _ROLES for message in rest):
            raise ProviderError("invalid")  # a tool message, or a system message later on
        body: dict[str, Any] = {
            "contents": [
                {"role": _ROLES[message.role], "parts": [{"text": message.content}]}
                for message in rest
            ],
            **self._options,
        }
        if lead:
            text = "\n\n".join(message.content for message in messages[:lead])
            body["systemInstruction"] = {"parts": [{"text": text}]}
        return body

    def _usage(self, tokens: _Tokens | None) -> Usage:
        tokens = tokens or _Tokens()
        # Thinking is billed as output, and counted apart from the reply.
        return Usage(
            input_tokens=tokens.prompt_token_count + tokens.tool_use_prompt_token_count,
            output_tokens=tokens.candidates_token_count + tokens.thoughts_token_count,
            provider=self.name,
            model=self.model,
        )


def _text(candidate: _Candidate) -> str:
    return "".join(part.text for part in candidate.content.parts if not part.thought)


def _check(reply: _Reply) -> None:
    if reply.error is not None:
        status = reply.error.get("status") if isinstance(reply.error, dict) else None
        raise ProviderError(_STREAM_ERRORS.get(str(status), "invalid"))
    if reply.prompt_feedback is not None and reply.prompt_feedback.block_reason:
        raise ProviderError("refused")


def _finish(reason: str | None) -> FinishReason:
    if reason in _REFUSED:
        raise ProviderError("refused")
    if reason == "STOP":
        return "stop"
    if reason in ("MAX_TOKENS", "CONTINUATION"):
        return "length"
    raise ProviderError("invalid")  # unknown, and may be a refusal: never fall back
