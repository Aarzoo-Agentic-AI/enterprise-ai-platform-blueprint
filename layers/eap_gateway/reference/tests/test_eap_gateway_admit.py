import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

# `import ...` sorts before `from ... import ...`, so this order is valid for any layer name.
import eap_contracts as contracts
from eap_contracts import Context, Decision, Message, Principal
from eap_gateway import (
    AdmitLayer,
    GatewayConfig,
    InMemoryLimiter,
    load_config,
    load_gateway,
)
from eap_provider_mock import MockProvider

EXAMPLE = Path(__file__).parents[1] / "examples" / "gateway.yaml"
VALID: dict[str, Any] = {
    "default_route": "chat",
    "targets": {"a": {"zone": "z", "timeout_ms": 1}, "b": {"zone": "y", "timeout_ms": 1}},
    "routes": {"chat": {"targets": ["a"], "zones": ["z"], "tenants": ["acme"]}},
}


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def request(tenant: str = "acme", principal: str | None = "app", **metadata: Any) -> Context:
    return Context(
        request_id="r1",
        tenant_id=tenant,
        principal=Principal(id=principal) if principal is not None else None,
        messages=[Message(role="user", content="hello")],
        metadata=metadata,
    )


def admit(layer: AdmitLayer, context: Context) -> Decision:
    after, decision = asyncio.run(layer.process(context))
    assert after is context
    return decision


def layer(per_minute: int = 60, clock: Clock | None = None) -> AdmitLayer:
    config = GatewayConfig.model_validate(VALID)
    return AdmitLayer(config, InMemoryLimiter(per_minute, clock or Clock()))


# --- The layer ---


def test_it_implements_the_interface() -> None:
    assert isinstance(layer(), contracts.Layer)
    assert (layer().name, layer().stage, layer().fail_mode) == ("gateway.admit", "pre", "closed")


def test_allowed() -> None:
    assert admit(layer(), request()) == Decision.allow()


@pytest.mark.parametrize(
    "context",
    [
        request("other"),
        request(gateway={"route": "unknown"}),
        request(gateway={"route": 1}),
        request(gateway=[]),
    ],
)
def test_unknown_and_forbidden_routes_look_the_same(context: Context) -> None:
    assert admit(layer(), context) == Decision.block("model_not_allowed")


def test_guessing_route_names_is_limited_too() -> None:
    check = layer(per_minute=1)
    guess = request(gateway={"route": "secret"})
    assert admit(check, guess) == Decision.block("model_not_allowed")
    assert admit(check, guess) == Decision.block("rate_limited")


def test_limits_are_per_tenant_and_caller() -> None:
    config = GatewayConfig.model_validate(
        {**VALID, "routes": {"chat": {"targets": ["a"], "zones": ["z"], "tenants": ["*"]}}}
    )
    check = AdmitLayer(config, InMemoryLimiter(1, Clock()))
    for context in (
        request(),
        request("other"),
        request(principal="app2"),
        request(principal=None),
    ):
        assert admit(check, context) == Decision.allow()
        assert admit(check, context) == Decision.block("rate_limited")


def test_a_failing_limiter_raises_so_the_pipeline_blocks() -> None:
    class Broken:
        async def allow(self, key: tuple[str, str]) -> bool:
            raise ConnectionError

    with pytest.raises(ConnectionError):
        admit(AdmitLayer(GatewayConfig.model_validate(VALID), Broken()), request())


# --- The limiter ---


def allowed(limiter: InMemoryLimiter, key: tuple[str, str] = ("t", "c")) -> bool:
    return asyncio.run(limiter.allow(key))


def test_the_bucket_refills_over_time() -> None:
    clock = Clock()
    limiter = InMemoryLimiter(6, clock)  # one more every 10 seconds
    assert [allowed(limiter) for _ in range(7)] == [True] * 6 + [False]
    clock.now = 9.9
    assert not allowed(limiter)
    clock.now = 10.1
    assert allowed(limiter)
    assert not allowed(limiter)
    clock.now = 1000
    assert [allowed(limiter) for _ in range(7)] == [True] * 6 + [False]  # never more than full


def test_a_bucket_never_holds_more_than_the_limit() -> None:
    clock = Clock()
    limiter = InMemoryLimiter(6, clock)
    assert allowed(limiter)
    clock.now = 50
    assert [allowed(limiter) for _ in range(7)] == [True] * 6 + [False]


def test_refused_requests_do_not_use_up_the_limit() -> None:
    clock = Clock()
    limiter = InMemoryLimiter(1, clock)
    assert allowed(limiter)
    for second in range(1, 60):
        clock.now = second
        assert not allowed(limiter)
    clock.now = 60.5
    assert allowed(limiter)


def test_callers_that_left_use_no_memory() -> None:
    clock = Clock()
    limiter = InMemoryLimiter(60, clock)
    for number in range(100):
        allowed(limiter, ("t", str(number)))
    clock.now = 30
    allowed(limiter, ("t", "0"))
    clock.now = 60
    allowed(limiter, ("t", "new"))
    assert set(limiter._buckets) == {("t", "0"), ("t", "new")}


# --- The configuration ---


def test_the_example_file_loads() -> None:
    config = load_config(EXAMPLE)
    assert config.default_route == "chat-standard"
    frontier = request(gateway={"route": "chat-frontier"})
    assert config.route_for(frontier) is config.routes["chat-frontier"]
    frontier.tenant_id = "other"
    assert config.route_for(frontier) is None


@pytest.mark.parametrize(
    "change",
    [
        {"default_route": "other"},
        {"default_rout": "chat"},
        {"requests_per_minute": 0},
        {"targets": {}},
        {"targets": {"a": {"zone": "z"}}},
        {"targets": {"a": {"zone": "z", "timeout_ms": 0}}},
        {"targets": {"a": {"zone": "", "timeout_ms": 1}}},
        {"targets": {"a": {"zone": "z", "timeout_ms": 1, "api_key": "x"}}},
        {"routes": {}},
        {"routes": {"chat": {"targets": [], "zones": ["z"], "tenants": ["t"]}}},
        {"routes": {"chat": {"targets": ["a"], "zones": ["z"], "tenants": []}}},
        {"routes": {"chat": {"targets": ["a"], "zones": ["z"]}}},
        {"routes": {"chat": {"targets": ["a"], "zones": [], "tenants": ["t"]}}},
        {"routes": {"chat": {"targets": ["c"], "zones": ["z"], "tenants": ["t"]}}},
        {"routes": {"chat": {"targets": ["a", "a"], "zones": ["z"], "tenants": ["t"]}}},
        {"routes": {"chat": {"targets": ["a", "b"], "zones": ["z"], "tenants": ["t"]}}},
        {"routes": {"chat": {"targets": ["a"], "zones": ["z"], "tenants": "acme"}}},
    ],
)
def test_wrong_settings_are_errors(change: dict[str, Any]) -> None:
    GatewayConfig.model_validate(VALID)
    with pytest.raises(ValidationError):
        GatewayConfig.model_validate({**VALID, **change})


@pytest.mark.parametrize("text", ["", "gateway:\n", "gateway: {}\nother: 1\n"])
def test_wrong_files_are_errors(tmp_path: Path, text: str) -> None:
    path = tmp_path / "gateway.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


def test_load_gateway_uses_the_configured_limit(tmp_path: Path) -> None:
    path = tmp_path / "gateway.yaml"
    path.write_text(
        "gateway:\n"
        "  default_route: chat\n"
        "  requests_per_minute: 1\n"
        "  targets: {a: {zone: z, timeout_ms: 1000}}\n"
        "  routes: {chat: {targets: [a], zones: [z], tenants: [acme]}}\n",
        encoding="utf-8",
    )
    check, gateway = load_gateway(path, {"a": MockProvider()})
    assert admit(check, request()) == Decision.allow()
    assert admit(check, request()) == Decision.block("rate_limited")
    assert asyncio.run(gateway.call(request())).usage.attempts == 1

    class NoTargets:
        async def order(self, context: Context, targets: Sequence[str]) -> Sequence[str]:
            return []

    _, gateway = load_gateway(path, {"a": MockProvider()}, router=NoTargets())
    with pytest.raises(ValueError, match="own targets"):
        asyncio.run(gateway.call(request()))

    check, _ = load_gateway(path, {"a": MockProvider()}, limiter=InMemoryLimiter(5))
    assert [admit(check, request()).blocks for _ in range(6)] == [False] * 5 + [True]
