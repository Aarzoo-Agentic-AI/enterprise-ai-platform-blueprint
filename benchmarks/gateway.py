"""Measure the time the AI Gateway adds. `uv run tasks.py bench gateway`.

The mock model answers at once, so what is left is the gateway itself. How it is measured is in
README.md; the published numbers are in results/gateway.md.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import platform
import sys
import threading
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path

import httpx
import uvicorn

from eap_contracts import Context, Message, Principal, Provider, StreamChunk
from eap_gateway import AdmitLayer, Gateway, GatewayConfig, InMemoryLimiter
from eap_gateway.keys import Caller, InMemoryKeys, hash_key, new_key
from eap_gateway.service import create_app
from eap_pipeline import DirectCall, Pipeline, PipelineConfig
from eap_provider_mock import MockProvider

RESULTS = Path(__file__).resolve().parent / "results" / "gateway.md"
ROUNDS = 2000
WARM_UP = 200
MESSAGES = [Message(role="user", content="Why was I charged $40?")]
CONFIG = GatewayConfig.model_validate(
    {
        "default_route": "chat",
        "requests_per_minute": 10**9,
        "targets": {
            "primary": {"zone": "z", "timeout_ms": 5000},
            "backup": {"zone": "z", "timeout_ms": 5000},
        },
        "routes": {"chat": {"targets": ["primary", "backup"], "zones": ["z"], "tenants": ["acme"]}},
    }
)

Step = Callable[[], Awaitable[None]]
Times = dict[str, list[float]]


def context() -> Context:
    return Context(
        request_id="r",
        tenant_id="acme",
        principal=Principal(id="app"),
        messages=[message.model_copy() for message in MESSAGES],
    )


def make_gateway(first: Provider | None = None) -> Gateway:
    primary = first or MockProvider(name="primary")
    return Gateway(CONFIG, {"primary": primary, "backup": MockProvider(name="backup")})


def make_pipeline(gateway: bool) -> Pipeline:
    if not gateway:
        config = PipelineConfig.model_validate({"call": "gateway"})
        return Pipeline(config, [], DirectCall(MockProvider()))
    config = PipelineConfig.model_validate({"pre": ["gateway.admit"], "call": "gateway"})
    admit = AdmitLayer(CONFIG, InMemoryLimiter(CONFIG.requests_per_minute))
    return Pipeline(config, [admit], make_gateway())


async def first_text(stream: AsyncGenerator[StreamChunk, None]) -> None:
    async with contextlib.aclosing(stream):
        async for chunk in stream:
            if chunk.text:
                return


def library_steps() -> dict[str, Step]:
    provider = MockProvider()
    gateway, failing = make_gateway(), make_gateway(MockProvider("error", name="primary"))
    bare, full = make_pipeline(gateway=False), make_pipeline(gateway=True)
    request = context()

    async def direct() -> None:
        await provider.complete(MESSAGES)

    async def through() -> None:
        await gateway.call(request)

    async def fallback() -> None:
        assert (await failing.call(request)).usage.attempts == 2

    async def direct_stream() -> None:
        await first_text(provider.stream(MESSAGES))

    async def through_stream() -> None:
        await first_text(gateway.stream(request))

    async def bare_pipeline() -> None:
        assert (await bare.run(context())).outcome == "allowed"

    async def full_pipeline() -> None:
        assert (await full.run(context())).outcome == "allowed"

    return {
        "Direct call to the model": direct,
        "Gateway": through,
        "Gateway, first model down": fallback,
        "Direct call, first text": direct_stream,
        "Gateway, first text": through_stream,
        "Pipeline without the gateway": bare_pipeline,
        "Pipeline with admission and gateway": full_pipeline,
    }


@contextlib.contextmanager
def server(key: str, pipeline: Pipeline | None = None) -> Iterator[str]:
    """The HTTP service on a free port of this machine, in its own thread."""
    keys = InMemoryKeys({hash_key(key): Caller(tenant_id="acme", principal_id="app")})
    app = create_app(pipeline or make_pipeline(gateway=True), CONFIG, keys)
    running = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 30
        while not running.started:
            if time.monotonic() > until or not thread.is_alive():
                raise RuntimeError("the server didn't start")
            time.sleep(0.01)
        port = running.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        running.should_exit = True
        thread.join(10)


@contextlib.asynccontextmanager
async def http_steps() -> AsyncIterator[dict[str, Step]]:
    key = new_key()
    messages = [{"role": m.role, "content": m.content} for m in MESSAGES]
    body = {"model": "chat", "messages": messages}
    path = "/v1/chat/completions"
    with server(key) as url:
        headers = {"Authorization": f"Bearer {key}"}
        # trust_env=False: no proxy between the client and this machine.
        async with httpx.AsyncClient(base_url=url, headers=headers, trust_env=False) as client:

            async def health() -> None:
                assert (await client.get("/health")).status_code == 200

            async def whole() -> None:
                assert (await client.post(path, json=body)).status_code == 200

            async def stream() -> None:
                streamed = {**body, "stream": True}
                async with client.stream("POST", path, json=streamed) as response:
                    assert response.status_code == 200
                    lines = [line async for line in response.aiter_lines() if line]
                assert lines[-1] == "data: [DONE]"

            yield {
                "HTTP round trip without any work (`/health`)": health,
                "HTTP service, whole reply": whole,
                "HTTP service, streamed reply to the end": stream,
            }


async def measure(steps: dict[str, Step], rounds: int, warm_up: int) -> Times:
    """One request at a time. The steps take turns, so a busy moment hits them all."""
    times: Times = {name: [] for name in steps}
    for number in range(warm_up + rounds):
        for name, step in steps.items():
            started = time.perf_counter()
            await step()
            elapsed = (time.perf_counter() - started) * 1000
            if number >= warm_up:
                times[name].append(elapsed)
    return times


async def measure_all(rounds: int, warm_up: int) -> tuple[Times, Times]:
    library = await measure(library_steps(), rounds, warm_up)
    async with http_steps() as steps:
        return library, await measure(steps, rounds, warm_up)


def percentile(values: list[float], percent: int) -> float:
    """The smallest value that is at least as large as `percent` % of all values."""
    ordered = sorted(values)
    return ordered[max(-(-len(ordered) * percent // 100), 1) - 1]


def table(times: Times) -> list[str]:
    lines = ["| Measured | p50 | p95 | p99 |", "|---|---|---|---|"]
    for name, values in times.items():
        cells = " | ".join(f"{percentile(values, p):.2f} ms" for p in (50, 95, 99))
        lines.append(f"| {name} | {cells} |")
    return lines


def added(times: Times, name: str, baseline: str) -> str:
    def difference(percent: int) -> float:
        return percentile(times[name], percent) - percentile(times[baseline], percent)

    return f"| {name} | {baseline} | {difference(50):.2f} ms | {difference(95):.2f} ms |"


def report(library: Times, http: Times, rounds: int) -> str:
    versions = f"Python {platform.python_version()}, {platform.system()}, {os.cpu_count()} cores"
    both = {**library, **http}
    lines = [
        "# AI Gateway: time added",
        "",
        "Written by `uv run tasks.py bench gateway --write`. Don't edit it by hand. How it is",
        "measured, and its limits: [README.md](../README.md#how-the-gateway-is-measured).",
        "",
        f"Measured on one computer: {versions}. {rounds} requests each, one at a time.",
        "",
        "## Added by the gateway",
        "",
        "The difference between the two medians (p50), and between the two 95th percentiles (p95).",
        "",
        "| | Compared with | p50 | p95 |",
        "|---|---|---|---|",
        added(both, "Gateway", "Direct call to the model"),
        added(both, "Gateway, first text", "Direct call, first text"),
        added(both, "Gateway, first model down", "Gateway"),
        added(both, "Pipeline with admission and gateway", "Pipeline without the gateway"),
        added(both, "HTTP service, whole reply", "Pipeline with admission and gateway"),
        added(both, "HTTP service, whole reply", "HTTP round trip without any work (`/health`)"),
        "",
        "## In the library",
        "",
        *table(library),
        "",
        "## Over HTTP, on the same machine",
        "",
        *table(http),
        "",
    ]
    return "\n".join(lines)


def main(args: list[str]) -> None:
    # The fallback step would log every simulated outage, and time the writing of it.
    logging.getLogger("eap_gateway").setLevel(logging.CRITICAL)
    text = report(*asyncio.run(measure_all(ROUNDS, WARM_UP)), ROUNDS)
    print(text)
    if "--write" in args:
        RESULTS.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
