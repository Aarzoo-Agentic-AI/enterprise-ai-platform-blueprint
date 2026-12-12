"""The HTTP service: an OpenAI-compatible endpoint in front of the pipeline.

Needs the `service` extra. The rules are in design.md ("The HTTP service").
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol

from fastapi import FastAPI, Request
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from eap_contracts import AUDIT_UNAVAILABLE, BUDGET_EXCEEDED, Action, Context, Outcome, Principal
from eap_gateway.config import GatewayConfig
from eap_gateway.keys import Caller, KeyStore, hash_key
from eap_gateway.layer import MODEL_NOT_ALLOWED, RATE_LIMITED, AdmitLayer
from eap_gateway.wire import DONE, ApiError, ChatRequest, Reply, event, parse_request, to_json

logger = logging.getLogger("eap_gateway")


class Result(Protocol):
    """How a request ended, such as `PipelineResult`."""

    @property
    def outcome(self) -> Outcome: ...
    @property
    def status(self) -> int: ...
    @property
    def reply(self) -> str: ...
    @property
    def context(self) -> Context: ...


class Stream(Protocol):
    """One streamed reply, such as `PipelineStream`."""

    def __aiter__(self) -> AsyncIterator[str]: ...
    @property
    def outcome(self) -> Outcome | None: ...
    @property
    def result(self) -> Result: ...


class Runner(Protocol):
    """What the service passes requests to, such as `Pipeline`."""

    async def run(self, context: Context) -> Result: ...
    def stream(self, context: Context) -> AbstractAsyncContextManager[Stream]: ...


def create_app(
    runner: Runner,
    config: GatewayConfig,
    keys: KeyStore,
    max_body_bytes: int = 1_000_000,
    body_timeout_s: float = 10,
) -> FastAPI:
    """The service as an ASGI app. `config` is the gateway's, to list the routes."""
    # No API pages: they would be open to everyone.
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    async def caller_of(request: Request) -> Caller:
        # Tenant and caller come from the key only, never from the body or another header.
        scheme, _, key = request.headers.get("authorization", "").partition(" ")
        caller = await keys.find(hash_key(key)) if scheme.lower() == "bearer" else None
        if caller is None:
            raise ApiError(401, "invalid_api_key", "The API key is missing or wrong.")
        return caller

    async def chat(request: Request) -> Response:
        caller = await caller_of(request)
        body = await _read(request, max_body_bytes, body_timeout_s)
        asked = parse_request(body, may_send_system=caller.may_send_system)
        return _PipelineResponse(runner, asked, caller)

    async def models(request: Request) -> Response:
        tenant = (await caller_of(request)).tenant_id
        names = [name for name, route in config.routes.items() if route.allows(tenant)]
        data = [{"id": n, "object": "model", "created": 0, "owned_by": "gateway"} for n in names]
        return _json({"object": "list", "data": data})

    async def health(request: Request) -> Response:
        return _json({"status": "ok"})

    async def no_endpoint(request: Request, error: Exception) -> Response:
        status = error.status_code if isinstance(error, HTTPException) else 500
        return _error(ApiError(status, "invalid_request", "No such endpoint or method."))

    app.add_api_route("/v1/chat/completions", _guarded(chat), methods=["POST"])
    app.add_api_route("/v1/models", _guarded(models), methods=["GET"])
    app.add_api_route("/health", _guarded(health), methods=["GET"])
    app.add_exception_handler(HTTPException, no_endpoint)
    return app


Endpoint = Callable[[Request], Awaitable[Response]]


def _guarded(endpoint: Endpoint) -> Endpoint:
    """Turn every failure into an answer. A server that logs an unhandled exception would
    also log its text, which can contain a prompt or a key."""

    async def guarded(request: Request) -> Response:
        try:
            return await endpoint(request)
        except ApiError as error:
            return _error(error)
        except ClientDisconnect:
            return Response(status_code=499)  # nobody reads it
        except Exception as error:
            return _error(_unexpected(error))

    return guarded


async def _read(request: Request, max_bytes: int, timeout_s: float) -> bytes:
    body = bytearray()
    try:
        async with asyncio.timeout(timeout_s):
            async for part in request.stream():
                body += part
                if len(body) > max_bytes:
                    raise ApiError(413, "request_too_large", "The request body is too large.")
    except TimeoutError:
        raise ApiError(408, "request_timeout", "The request took too long to arrive.") from None
    return bytes(body)


class _PipelineResponse(Response):
    """Runs the pipeline while it answers, so that the run stops when the client leaves."""

    def __init__(self, runner: Runner, asked: ChatRequest, caller: Caller) -> None:
        super().__init__()
        self._runner = runner
        self._asked = asked
        self._id = uuid.uuid4().hex
        self._reply = Reply(self._id, asked.model, int(time.time()))
        self._context = Context(
            request_id=self._id,
            tenant_id=caller.tenant_id,
            principal=Principal(id=caller.principal_id),
            messages=[message.to_message() for message in asked.messages],
            metadata={"gateway": {"route": asked.model}},
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        work = asyncio.create_task(self._answer(_Sender(scope, receive, send, self._id)))
        gone = asyncio.create_task(_disconnected(receive))
        try:
            await asyncio.wait({work, gone}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            work.cancel()
            gone.cancel()
            await asyncio.gather(work, gone, return_exceptions=True)

    async def _answer(self, client: _Sender) -> None:
        try:
            await (self._stream(client) if self._asked.stream else self._whole(client))
        except Exception as error:
            await client.fail(_unexpected(error))

    async def _whole(self, client: _Sender) -> None:
        result = await self._runner.run(self._context)
        if result.outcome != "allowed":
            return await client.fail(_failure(result))
        usage = result.context.usage
        await client.whole(self._reply.whole(result.reply, _finish_reason(result), usage))

    async def _stream(self, client: _Sender) -> None:
        async with self._runner.stream(self._context) as stream:
            texts = aiter(stream)
            first = await anext(texts, "")
            # If it has already ended without a reply, the status can still say so.
            refused = stream.outcome in ("blocked", "error")
            if not refused:
                await client.event(self._reply.chunk({"role": "assistant", "content": first}))
                async for text in texts:
                    if stream.outcome != "error":  # the message then goes into the error event
                        await client.event(self._reply.chunk({"content": text}))
        result = stream.result
        if refused or result.outcome == "error":
            return await client.fail(_failure(result))
        await client.event(self._reply.chunk({}, _finish_reason(result)))
        if self._asked.stream_options and self._asked.stream_options.include_usage:
            await client.event(self._reply.usage(result.context.usage))
        await client.end(DONE)


class _Sender:
    """Sends one whole answer or one event stream."""

    def __init__(self, scope: Scope, receive: Receive, send: Send, request_id: str) -> None:
        self._asgi = (scope, receive, send)
        self._send = send
        self._request_id = request_id
        self._streaming = False

    async def whole(self, body: dict[str, Any]) -> None:
        await self._respond(_json(body))

    async def event(self, data: dict[str, Any]) -> None:
        if not self._streaming:
            head = Response(media_type="text/event-stream", headers=self._headers())
            head.headers["x-accel-buffering"] = "no"  # or a proxy may collect the pieces
            del head.headers["content-length"]
            start = {"type": "http.response.start", "status": 200, "headers": head.raw_headers}
            await self._send(start)
            self._streaming = True
        await self._body(event(data), more=True)

    async def end(self, last: bytes) -> None:
        await self._body(last, more=False)

    async def fail(self, error: ApiError) -> None:
        if self._streaming:
            await self.end(event(error.body))
        else:
            await self._respond(_error(error))

    async def _respond(self, response: Response) -> None:
        response.headers.update(self._headers())
        await response(*self._asgi)

    async def _body(self, body: bytes, *, more: bool) -> None:
        await self._send({"type": "http.response.body", "body": body, "more_body": more})

    def _headers(self) -> dict[str, str]:
        return {"x-request-id": self._request_id, "cache-control": "no-store"}


async def _disconnected(receive: Receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass


def _finish_reason(result: Result) -> str:
    return (
        "content_filter" if result.outcome == "blocked" else result.context.finish_reason or "stop"
    )


def _failure(result: Result) -> ApiError:
    if result.outcome != "blocked":
        return ApiError(result.status, "model_unavailable", result.reply)
    for step in result.context.trace:
        if step.layer == AdmitLayer.name:
            if RATE_LIMITED in step.reasons:
                return ApiError(429, "rate_limited", "Too many requests. Please try again later.")
            if MODEL_NOT_ALLOWED in step.reasons:
                message = "This model doesn't exist, or you may not use it."
                return ApiError(404, "model_not_found", message, "model")
        # Whichever layer enforces budgets, as long as it decided before the model call.
        if step.stage == "pre" and step.action is Action.BLOCK and not step.failed:
            if BUDGET_EXCEEDED in step.reasons:
                message = "The monthly AI budget is used up. Ask your administrator to raise it."
                return ApiError(429, "insufficient_quota", message)
            if AUDIT_UNAVAILABLE in step.reasons:
                # An outage, not a policy refusal: the request may be sent again later.
                message = "Requests can't be recorded right now. Please try again later."
                return ApiError(503, "service_unavailable", message)
    return ApiError(result.status, "blocked", result.reply)


def _unexpected(error: Exception) -> ApiError:
    logger.error("service: %s", type(error).__name__)
    return ApiError(500, "internal_error", "Something went wrong. Please try again later.")


def _json(body: dict[str, Any], status: int = 200) -> Response:
    return Response(to_json(body), status_code=status, media_type="application/json")


def _error(error: ApiError) -> Response:
    response = _json(error.body, error.status)
    # Retries multiply load in an outage, so OpenAI's SDKs shouldn't retry on their own.
    response.headers["x-should-retry"] = "false"
    if error.status == 401:
        response.headers["www-authenticate"] = "Bearer"
    return response
