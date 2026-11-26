"""What the hosted providers share: one request, without retries, redirects, or error texts.

A vendor's error text can repeat the prompt, so only the status of an error is used. Its body
isn't read.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Mapping
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from eap_contracts import ProviderError, ProviderErrorKind

MAX_REPLY_BYTES = 10_000_000
MAX_EVENT_BYTES = 1_000_000
# The gateway and the pipeline have the real limits. These only end a call nobody limits.
TIMEOUT = httpx.Timeout(300, connect=10, pool=10)


@dataclass(frozen=True)
class Vendor:
    base_url: str
    key_name: str
    """The environment variable with the key."""
    options: Mapping[str, Any] = field(default_factory=dict)
    """Sent with every request."""


def check_key(key: str, name: str) -> str:
    """Refuse a key that can't be in an HTTP header: the HTTP library's error would repeat it."""
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError(f"{name} is missing, or has characters that aren't allowed in a key")
    return key


def kind_of(status: int) -> ProviderErrorKind:
    """404 is `unavailable`: usually a retired model. 498 is Groq's "no capacity".

    402 is a used-up credit or a billing problem, so another vendor can still answer.
    """
    if status in (401, 403):
        return "auth"
    if status in (402, 429):
        return "rate_limited"
    if 400 <= status < 500 and status not in (404, 498):
        return "invalid"
    return "unavailable"


def parse[M: BaseModel](model: type[M], data: bytes) -> M:
    try:
        return model.model_validate_json(data)
    except ValidationError:  # its text repeats the reply
        raise ProviderError("unavailable") from None


class VendorHttp:
    """One vendor's address and key. Safe to share between concurrent requests."""

    def __init__(
        self,
        base_url: str,
        headers: Mapping[str, str],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={**headers, "Content-Type": "application/json"},
            timeout=TIMEOUT,
            follow_redirects=False,
            transport=transport,
        )

    async def post(self, path: str, body: dict[str, Any]) -> bytes:
        """The whole reply."""
        reply = bytearray()
        async with self._send(path, body) as response:
            async for part in response.aiter_bytes():
                reply += part
                if len(reply) > MAX_REPLY_BYTES:
                    raise ProviderError("unavailable")
        return bytes(reply)

    async def events(self, path: str, body: dict[str, Any]) -> AsyncGenerator[bytes, None]:
        """The data of each server-sent event. Closing the generator closes the connection."""
        async with self._send(path, body) as response, aclosing(_lines(response)) as lines:
            data = b""
            async for line in lines:
                if line.startswith(b"data:"):
                    data += line.removeprefix(b"data:").removeprefix(b" ") + b"\n"
                    if len(data) > MAX_EVENT_BYTES:
                        raise ProviderError("unavailable")
                elif not line and data:
                    yield data.removesuffix(b"\n")
                    data = b""

    async def aclose(self) -> None:
        await self._client.aclose()

    @asynccontextmanager
    async def _send(self, path: str, body: dict[str, Any]) -> AsyncGenerator[httpx.Response, None]:
        try:
            # json.dumps writes plain ASCII, so no text in a prompt can fail to encode.
            content = json.dumps(body).encode()
            async with self._client.stream("POST", path, content=content) as response:
                if response.status_code != 200:
                    raise ProviderError(kind_of(response.status_code))
                yield response
        except httpx.HTTPError:
            raise ProviderError("unavailable") from None


async def _lines(response: httpx.Response) -> AsyncGenerator[bytes, None]:
    # Not httpx's own line reader: it also splits at characters such as U+2028, which may stand
    # unescaped in a model's text. An unfinished last line is dropped, as the standard says.
    buffer = b""
    async for part in response.aiter_bytes():
        *lines, buffer = (buffer + part).split(b"\n")
        if len(buffer) > MAX_EVENT_BYTES:
            raise ProviderError("unavailable")
        for line in lines:
            yield line.removesuffix(b"\r")
