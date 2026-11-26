"""OpenAI and Groq: both use the Chat Completions API."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from eap_contracts import (
    Completion,
    FinishReason,
    Message,
    ProviderError,
    ProviderErrorKind,
    StreamChunk,
    Usage,
)
from eap_provider_hosted.http import VendorHttp, check_key

_PATH = "/chat/completions"
_DONE = b"[DONE]"

# Errors inside a stream have no status, only a type. Any other type may be a refusal, so it
# counts as `invalid`, which never falls back to another model.
_STREAM_ERRORS: dict[str, ProviderErrorKind] = {
    "server_error": "unavailable",
    "internal_server_error": "unavailable",
    "service_unavailable_error": "unavailable",
    "rate_limit_error": "rate_limited",
    "insufficient_quota": "rate_limited",
}


@dataclass(frozen=True)
class Vendor:
    base_url: str
    key_name: str
    """The environment variable with the key."""
    options: Mapping[str, Any] = field(default_factory=dict)
    """Sent with every request."""


OPENAI = Vendor("https://api.openai.com/v1", "OPENAI_API_KEY", {"store": False})
GROQ = Vendor("https://api.groq.com/openai/v1", "GROQ_API_KEY")  # has no `store`


class _Text(BaseModel):
    content: str | None = None
    refusal: str | None = None


class _Tokens(BaseModel):
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)


class _Choice(BaseModel):
    message: _Text
    finish_reason: str


class _Reply(BaseModel):
    choices: list[_Choice] = Field(min_length=1)
    usage: _Tokens | None = None


class _Delta(BaseModel):
    delta: _Text = _Text()
    finish_reason: str | None = None


class _GroqPart(BaseModel):
    error: str | None = None
    usage: _Tokens | None = None


class _Chunk(BaseModel):
    choices: list[_Delta] = []
    usage: _Tokens | None = None
    error: Any = None
    x_groq: _GroqPart | None = None


class OpenAIChatProvider:
    """One model of one vendor. Safe to share between concurrent requests."""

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
        self._options = {**vendor.options, "max_completion_tokens": max_output_tokens}
        headers = {"Authorization": f"Bearer {check_key(key, vendor.key_name)}"}
        self._http = VendorHttp(vendor.base_url, headers, transport)

    async def complete(self, messages: Sequence[Message]) -> Completion:
        data = await self._http.post(_PATH, self._body(messages))
        reply = _parse(_Reply, data)
        choice = reply.choices[0]
        finish_reason = _finish(choice.finish_reason, choice.message)
        return Completion(
            text=choice.message.content or "",
            usage=self._usage(reply.usage),
            finish_reason=finish_reason,
        )

    async def stream(self, messages: Sequence[Message]) -> AsyncGenerator[StreamChunk, None]:
        body = self._body(messages)
        body |= {"stream": True, "stream_options": {"include_usage": True}}
        finish_reason: FinishReason | None = None
        # The tokens come last, so a stream that is stopped early reports none.
        yield StreamChunk(usage=self._usage(None))
        async with aclosing(self._http.events(_PATH, body)) as events:
            async for data in events:
                if data == _DONE:
                    if finish_reason is None:
                        break
                    yield StreamChunk(finish_reason=finish_reason)
                    return
                chunk = _parse(_Chunk, data)
                _check(chunk)
                for choice in chunk.choices:
                    if choice.finish_reason is not None or choice.delta.refusal:
                        finish_reason = _finish(choice.finish_reason, choice.delta)
                    if choice.delta.content:
                        yield StreamChunk(text=choice.delta.content)
                tokens = chunk.usage or (chunk.x_groq and chunk.x_groq.usage)
                if tokens:
                    yield StreamChunk(usage=self._usage(tokens))
        raise ProviderError("unavailable")  # it broke off: not a complete reply

    async def aclose(self) -> None:
        await self._http.aclose()

    def _body(self, messages: Sequence[Message]) -> dict[str, Any]:
        if any(message.role == "tool" for message in messages):
            raise ProviderError("invalid")  # needs a tool call, which isn't supported
        turns = [{"role": message.role, "content": message.content} for message in messages]
        return {"model": self.model, "messages": turns, **self._options}

    def _usage(self, tokens: _Tokens | None) -> Usage:
        tokens = tokens or _Tokens()
        return Usage(
            input_tokens=tokens.prompt_tokens,
            output_tokens=tokens.completion_tokens,
            provider=self.name,
            model=self.model,
        )


def _parse[M: BaseModel](model: type[M], data: bytes) -> M:
    try:
        return model.model_validate_json(data)
    except ValidationError:  # its text repeats the reply
        raise ProviderError("unavailable") from None


def _finish(reason: str | None, text: _Text) -> FinishReason:
    if text.refusal or reason == "content_filter":
        raise ProviderError("refused")
    if reason == "stop":
        return "stop"
    if reason == "length":
        return "length"
    raise ProviderError("invalid")  # unknown, and may be a refusal: never fall back


def _check(chunk: _Chunk) -> None:
    if chunk.error:
        error_type = chunk.error.get("type") if isinstance(chunk.error, dict) else None
        raise ProviderError(_STREAM_ERRORS.get(str(error_type), "invalid"))
    if chunk.x_groq is not None and chunk.x_groq.error:
        raise ProviderError("invalid")  # free text, without a type
