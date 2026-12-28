"""Anthropic: the Messages API.

A refusal is a normal reply with `stop_reason: "refusal"`, and it can come partway through a
stream. Models that think spend part of `max_tokens` on thinking, which isn't returned as text.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from typing import Any

import httpx
from pydantic import BaseModel, Field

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

ANTHROPIC = Vendor("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY")
_PATH = "/messages"
_VERSION = "2026-10-21"

# Errors inside a stream have no status, only a type. Any other type may be a refusal, so it
# counts as `invalid`, which never falls back to another model.
_STREAM_ERRORS: dict[str, ProviderErrorKind] = {
    "overloaded_error": "unavailable",
    "api_error": "unavailable",
    "timeout_error": "unavailable",
    "rate_limit_error": "rate_limited",
    "billing_error": "rate_limited",
}


class _Tokens(BaseModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cache_creation_input_tokens: int | None = Field(default=None, ge=0)
    cache_read_input_tokens: int | None = Field(default=None, ge=0)

    def update(self, newer: _Tokens | None) -> _Tokens:
        """The counts in a stream are totals so far: newer ones replace older ones."""
        if newer is None:
            return self
        changed = {name: value for name, value in newer if value is not None}
        return self.model_copy(update=changed)


class _Block(BaseModel):
    type: str
    text: str = ""


class _Reply(BaseModel):
    content: list[_Block]
    stop_reason: str | None
    usage: _Tokens = _Tokens()


class _Start(BaseModel):
    usage: _Tokens = _Tokens()


class _Delta(BaseModel):
    type: str | None = None
    text: str = ""
    stop_reason: str | None = None


class _Event(BaseModel):
    type: str
    message: _Start | None = None
    delta: _Delta = _Delta()
    usage: _Tokens | None = None
    error: Any = None


class AnthropicProvider:
    """One Anthropic model. Safe to share between concurrent requests."""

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
        self.name: str = name
        self.model: str = model
        self._options = {**vendor.options, "max_tokens": max_output_tokens}
        # The API takes the key in either header. Only this one is hidden in the HTTP
        # library's own output.
        headers = {
            "Authorization": f"Bearer {check_key(key, vendor.key_name)}",
            "anthropic-version": _VERSION,
        }
        self._http = VendorHttp(vendor.base_url, headers, transport)

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        reply = parse(_Reply, await self._http.post(_PATH, self._body(messages, tools)))
        finish_reason = _finish(reply.stop_reason)
        text = "".join(block.text for block in reply.content if block.type == "text")
        return Completion(text=text, usage=self._usage(reply.usage), finish_reason=finish_reason)

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        body = self._body(messages, tools) | {"stream": True}
        tokens = _Tokens()
        finish_reason: FinishReason | None = None
        yield StreamChunk(usage=self._usage(tokens))
        async with aclosing(self._http.events(_PATH, body)) as events:
            async for data in events:
                event = parse(_Event, data)
                if event.type == "error":
                    raise ProviderError(_stream_error(event.error))
                if event.type == "message_start" and event.message is not None:
                    tokens = tokens.update(event.message.usage)
                    yield StreamChunk(usage=self._usage(tokens))
                elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                    if event.delta.text:
                        yield StreamChunk(text=event.delta.text)
                elif event.type == "message_delta":
                    tokens = tokens.update(event.usage)
                    yield StreamChunk(usage=self._usage(tokens))  # also counts a refusal
                    if event.delta.stop_reason is not None:
                        finish_reason = _finish(event.delta.stop_reason)
                elif event.type == "message_stop":
                    if finish_reason is None:
                        break
                    yield StreamChunk(finish_reason=finish_reason)
                    return
                # Anything else, such as ping and thinking, isn't part of the reply.
        raise ProviderError("unavailable")  # it broke off: not a complete reply

    async def aclose(self) -> None:
        await self._http.aclose()

    def _body(self, messages: Sequence[Message], tools: Sequence[ToolSpec]) -> dict[str, Any]:
        if tools or any(message.tool_calls for message in messages):
            raise ProviderError("invalid")  # tool calls aren't supported by this adapter yet
        if any(message.role == "tool" for message in messages):
            raise ProviderError("invalid")  # needs a tool call, which isn't supported
        lead = 0
        while lead < len(messages) and messages[lead].role == "system":
            lead += 1
        body: dict[str, Any] = {"model": self.model, **self._options}
        if lead:
            body["system"] = "\n\n".join(message.content for message in messages[:lead])
        # A later system message stays in its place: current models accept it there.
        turns = [{"role": message.role, "content": message.content} for message in messages[lead:]]
        return body | {"messages": turns}

    def _usage(self, tokens: _Tokens) -> Usage:
        # Cached input is counted too, so nothing reads as free.
        counts = (
            tokens.input_tokens,
            tokens.cache_creation_input_tokens,
            tokens.cache_read_input_tokens,
        )
        return Usage(
            input_tokens=sum(count or 0 for count in counts),
            output_tokens=tokens.output_tokens or 0,
            provider=self.name,
            model=self.model,
        )


def _finish(reason: str | None) -> FinishReason:
    if reason == "refusal":
        raise ProviderError("refused")
    if reason in ("end_turn", "stop_sequence"):
        return "stop"
    if reason in ("max_tokens", "model_context_window_exceeded"):
        return "length"
    raise ProviderError("invalid")  # unknown, and may be a refusal: never fall back


def _stream_error(error: Any) -> ProviderErrorKind:
    error_type = error.get("type") if isinstance(error, dict) else None
    return _STREAM_ERRORS.get(str(error_type), "invalid")
