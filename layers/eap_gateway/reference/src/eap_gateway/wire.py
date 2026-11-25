"""The messages of the HTTP service, in the shape of the OpenAI Chat Completions API."""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from eap_contracts import Message, Role, Usage

Text = Annotated[str, StringConstraints(min_length=1)]
DONE = b"data: [DONE]\n\n"


class _Strict(BaseModel):
    # Anything unsupported is refused: ignoring `max_tokens` or `tools` would silently change
    # the cost or the meaning.
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ChatMessage(_Strict):
    role: Literal["user", "assistant", "system", "developer"]
    content: Text

    def to_message(self) -> Message:
        role: Role = "system" if self.role == "developer" else self.role
        return Message(role=role, content=self.content)


class StreamOptions(_Strict):
    include_usage: bool = False


class ChatRequest(_Strict):
    model: Text
    """The route."""
    messages: list[ChatMessage] = Field(min_length=1)
    stream: bool | None = None
    stream_options: StreamOptions | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.stream_options is not None and not self.stream:
            raise ValueError("stream_options needs stream")
        return self


class ApiError(Exception):
    """An error for the client, in our own words: never a layer's or a provider's."""

    def __init__(self, status: int, code: str, message: str, param: str | None = None) -> None:
        super().__init__(code)
        self.status = status
        kind = "invalid_request_error" if status < 500 else "server_error"
        error = {"message": message, "type": kind, "param": param, "code": code}
        self.body: dict[str, Any] = {"error": error}


def parse_request(body: bytes, *, may_send_system: bool) -> ChatRequest:
    try:
        request = ChatRequest.model_validate_json(body)
    except ValidationError as error:
        # The details can repeat the prompt, so only the place of the first problem is used.
        raise _invalid(error.errors(include_input=False)[0]["loc"]) from None
    for number, message in enumerate(request.messages):
        if message.role in ("system", "developer") and not may_send_system:
            raise _invalid(("messages", number, "role"))
    return request


def _invalid(place: tuple[int | str, ...]) -> ApiError:
    param = ".".join(str(part) for part in place)[:100] or None
    what = f"The parameter {param!r}" if param else "The request body"
    message = f"{what} is invalid, not supported, or not allowed."
    return ApiError(400, "invalid_request", message, param)


class Reply:
    """Builds the parts of one reply."""

    def __init__(self, request_id: str, model: str, created: int) -> None:
        self._head = {"id": f"chatcmpl-{request_id}", "created": created, "model": model}

    def whole(self, text: str, finish_reason: str, usage: Usage) -> dict[str, Any]:
        message = {"role": "assistant", "content": text, "refusal": None}
        return {
            **self._head,
            "object": "chat.completion",
            "choices": [_choice(finish_reason, message=message)],
            "usage": _usage(usage),
        }

    def chunk(self, delta: dict[str, str], finish_reason: str | None = None) -> dict[str, Any]:
        return self._chunk([_choice(finish_reason, delta=delta)])

    def usage(self, usage: Usage) -> dict[str, Any]:
        return {**self._chunk([]), "usage": _usage(usage)}

    def _chunk(self, choices: list[dict[str, Any]]) -> dict[str, Any]:
        return {**self._head, "object": "chat.completion.chunk", "choices": choices}


def _choice(finish_reason: str | None, **content: dict[str, Any]) -> dict[str, Any]:
    return {"index": 0, **content, "logprobs": None, "finish_reason": finish_reason}


def _usage(usage: Usage) -> dict[str, int]:
    total = usage.input_tokens + usage.output_tokens
    return {
        "prompt_tokens": usage.input_tokens,
        "completion_tokens": usage.output_tokens,
        "total_tokens": total,
    }


def to_json(data: dict[str, Any]) -> bytes:
    # Plain ASCII without line breaks: a model's text can't break the encoding, or start a
    # stream event of its own.
    return json.dumps(data).encode()


def event(data: dict[str, Any]) -> bytes:
    return b"data: " + to_json(data) + b"\n\n"
