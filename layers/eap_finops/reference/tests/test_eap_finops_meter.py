"""finops.meter: prices, the cost of each request on every path, the spend store, config."""

import asyncio
import json
import threading
from collections.abc import AsyncGenerator, Sequence
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import eap_contracts as contracts
from eap_contracts import (
    Action,
    Completion,
    Context,
    Decision,
    Message,
    StreamChunk,
    ToolSpec,
    Usage,
)
from eap_finops import (
    FinopsConfig,
    InMemorySpend,
    MeterLayer,
    Price,
    amount_text,
    cost,
    load_config,
    month_of,
)
from eap_gateway import Gateway, GatewayConfig
from eap_pipeline import AuditLog, DirectCall, Pipeline, PipelineConfig, PipelineResult
from eap_provider_mock import MockProvider

EXAMPLES = Path(__file__).parents[1] / "examples"
NOV = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
CONFIG = FinopsConfig.model_validate(
    {
        "currency": "USD",
        "prices_as_of": "2026-11-25",
        "prices": {"mock-1": {"input": "0.50", "output": "1.50"}},
    }
)


def usage(input_tokens: int = 56, output_tokens: int = 11, model: str | None = "mock-1") -> Usage:
    return Usage(input_tokens=input_tokens, output_tokens=output_tokens, model=model, attempts=1)


def context(used: Usage | None = None, route: str | None = "chat") -> Context:
    return Context(
        request_id="req-1",
        tenant_id="acme",
        messages=[Message(role="user", content="Secret 4711")],
        usage=used or Usage(),
        metadata={"gateway": {"route": route}} if route else {},
    )


def meter(ctx: Context, layer: MeterLayer | None = None) -> tuple[Context, Decision]:
    return asyncio.run((layer or MeterLayer(CONFIG, clock=lambda: NOV)).process(ctx))


# Prices and amounts


@pytest.mark.parametrize(
    ("tokens", "expected"),
    [
        ((56, 11), "0.0000445"),  # 56 x 0.50 + 11 x 1.50 = 44.5 per million
        ((1, 0), "0.0000005"),
        ((0, 1), "0.0000015"),
        ((1_000_000, 1_000_000), "2"),
        ((3, 7), "0.0000120"),
    ],
)
def test_cost_is_exact(tokens: tuple[int, int], expected: str) -> None:
    price = Price(input=Decimal("0.50"), output=Decimal("1.50"))
    assert cost(price, *tokens) == Decimal(expected)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Decimal("0.0000445"), "0.0000445"),
        (Decimal("1E-7"), "0.0000001"),
        (Decimal("12.50"), "12.5"),
        (Decimal("100"), "100"),
        (Decimal("0"), "0"),
        (Decimal("0.000"), "0"),
    ],
)
def test_amounts_are_plain_digits(value: Decimal, text: str) -> None:
    assert amount_text(value) == text


def test_a_million_small_costs_add_up_exactly() -> None:
    price = Price(input=Decimal("0.10"), output=Decimal("0.30"))
    total = sum((cost(price, 1, 1) for _ in range(1_000_000)), Decimal(0))
    assert total == Decimal("0.4")


# The meter


def test_follows_the_layer_interface() -> None:
    layer = MeterLayer(CONFIG)
    assert isinstance(layer, contracts.Layer)
    assert (layer.name, layer.stage, layer.fail_mode, layer.timeout_ms) == (
        "finops.meter",
        "finally",
        "open",
        100,
    )


def test_a_request_is_priced_and_added_to_the_month() -> None:
    layer = MeterLayer(CONFIG, clock=lambda: NOV)
    ctx, decision = meter(context(usage()), layer)
    assert decision.action is Action.ALLOW
    assert ctx.metadata["finops.meter"] == {
        "cost": "0.0000445",
        "currency": "USD",
        "priced": True,
        "model": "mock-1",
        "route": "chat",
        "month": "2026-11",
    }
    assert asyncio.run(layer.store.spent("acme", "2026-11")) == Decimal("0.0000445")
    assert asyncio.run(layer.store.spent("other", "2026-11")) == 0


def test_a_request_without_tokens_costs_nothing() -> None:
    layer = MeterLayer(CONFIG, clock=lambda: NOV)
    ctx, decision = meter(context(Usage()), layer)
    assert decision.action is Action.ALLOW
    assert ctx.metadata["finops.meter"]["cost"] == "0"
    assert ctx.metadata["finops.meter"]["route"] is None  # no model was called
    assert asyncio.run(layer.store.spent("acme", "2026-11")) == 0


@pytest.mark.parametrize("model", ["gpt-unknown", None])
def test_a_model_without_a_price_is_flagged_never_free(model: str | None) -> None:
    layer = MeterLayer(CONFIG, clock=lambda: NOV)
    ctx, decision = meter(context(usage(model=model)), layer)
    assert (decision.action, decision.reasons) == (Action.FLAG, ("unpriced_model",))
    assert ctx.metadata["finops.meter"]["cost"] is None
    assert ctx.metadata["finops.meter"]["priced"] is False
    assert [f.kind for f in ctx.findings] == ["unpriced_model"]
    assert asyncio.run(layer.store.spent("acme", "2026-11")) == 0


@pytest.mark.parametrize("route", ["has space", "x" * 200, 7])
def test_a_route_that_is_not_a_name_is_left_out(route: Any) -> None:
    ctx = context(usage())
    ctx.metadata["gateway"] = {"route": route}
    assert meter(ctx)[0].metadata["finops.meter"]["route"] is None


@pytest.mark.parametrize(
    ("moment", "month"),
    [
        (datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC), "2026-11"),
        (datetime(2026, 12, 1, 0, 0, tzinfo=UTC), "2026-12"),
        (datetime(2026, 12, 1, 1, 0, tzinfo=timezone(timedelta(hours=2))), "2026-11"),
        (datetime(2026, 12, 31, 20, 0, tzinfo=timezone(timedelta(hours=-5))), "2027-01"),
    ],
)
def test_months_are_calendar_months_in_utc(moment: datetime, month: str) -> None:
    assert month_of(moment) == month
    layer = MeterLayer(CONFIG, clock=lambda: moment)
    meter(context(usage()), layer)
    assert asyncio.run(layer.store.spent("acme", month)) == Decimal("0.0000445")


def test_another_price_source() -> None:
    class Contract:
        def price(self, model: str) -> Price | None:
            return Price(input=Decimal(1), output=Decimal(1)) if model == "mock-1" else None

    layer = MeterLayer(CONFIG, catalog=Contract(), clock=lambda: NOV)
    assert meter(context(usage()), layer)[0].metadata["finops.meter"]["cost"] == "0.000067"


# The spend store


def test_spend_adds_up_at_the_same_time() -> None:
    store = InMemorySpend()

    async def many() -> None:
        await asyncio.gather(*(store.add("acme", "2026-11", Decimal("0.001")) for _ in range(500)))

    threads = [threading.Thread(target=asyncio.run, args=(many(),)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert asyncio.run(store.spent("acme", "2026-11")) == Decimal("2.000")


def test_spend_is_kept_per_tenant_and_month() -> None:
    store = InMemorySpend()
    asyncio.run(store.add("acme", "2026-11", Decimal(1)))
    asyncio.run(store.add("acme", "2026-12", Decimal(2)))
    asyncio.run(store.add("beta", "2026-11", Decimal(4)))
    spent = [asyncio.run(store.spent(*key)) for key in [("acme", "2026-11"), ("beta", "2026-12")]]
    assert spent == [Decimal(1), Decimal(0)]


def test_a_negative_amount_is_refused() -> None:
    with pytest.raises(ValueError):
        asyncio.run(InMemorySpend().add("acme", "2026-11", Decimal(-1)))


# Configuration


def test_the_example_config_loads() -> None:
    settings = load_config(EXAMPLES / "finops.yaml")
    assert settings.prices["mock-1"] == Price(input=Decimal("0.5"), output=Decimal("1.5"))
    assert settings.budgets.for_tenant("acme") is not None
    assert settings.budgets.for_tenant("acme").monthly == Decimal(100)  # type: ignore[union-attr]
    assert settings.budgets.for_tenant("new-tenant").monthly == Decimal(10)  # type: ignore[union-attr]


def test_without_a_default_unlisted_tenants_have_no_budget() -> None:
    assert CONFIG.budgets.for_tenant("acme") is None


BASE = {"currency": "USD", "prices_as_of": "2026-11-25"}


@pytest.mark.parametrize(
    "data",
    [
        {"currency": "USD"},
        {**BASE, "currency": "usd"},
        {**BASE, "currency": "DOLLAR"},
        {**BASE, "prices_as_of": "soon"},
        {**BASE, "prices": {"mock-1": {"input": -1, "output": 1}}},
        {**BASE, "prices": {"mock-1": {"input": 1}}},
        {**BASE, "prices": {"mock-1": {"input": 1, "output": 1, "cached": 0.1}}},
        {**BASE, "prices": {"has space": {"input": 1, "output": 1}}},
        {**BASE, "prices": {"mock-1": {"input": "0.00000000001", "output": 1}}},
        {**BASE, "budgets": {"default": {"monthly": -5}}},
        {**BASE, "budgets": {"default": {"monthly": 5, "warn_at": 1.5}}},
        {**BASE, "budgets": {"tenants": {"acme": {"montly": 5}}}},
        {**BASE, "budgets": {"defaults": {"monthly": 5}}},
        {**BASE, "unpriced": "block"},
    ],
)
def test_mistakes_are_startup_errors(tmp_path: Path, data: dict[str, Any]) -> None:
    path = tmp_path / "finops.yaml"
    path.write_text(json.dumps({"finops": data}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


# In the pipeline


class BlockReply:
    """A post layer that blocks every reply, after the model was paid for."""

    name: str = "block_reply"
    stage: contracts.Stage = "post"
    fail_mode: contracts.FailMode = "closed"
    timeout_ms: int = 200

    async def process(self, ctx: Context) -> tuple[Context, Decision]:
        return ctx, Decision.block("unsafe_content")


class BlockAll:
    name: str = "block_all"
    stage: contracts.Stage = "pre"
    fail_mode: contracts.FailMode = "closed"
    timeout_ms: int = 200

    async def process(self, ctx: Context) -> tuple[Context, Decision]:
        return ctx, Decision.block("prompt_injection")


class Down:
    name: str = "down"
    model: str = "mock-1"

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        raise contracts.ProviderError("unavailable")

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        raise contracts.ProviderError("unavailable")
        yield StreamChunk()  # pragma: no cover


GATEWAY = GatewayConfig.model_validate(
    {
        "default_route": "chat",
        "targets": {
            "primary": {"zone": "z", "timeout_ms": 5000},
            "backup": {"zone": "z", "timeout_ms": 5000},
        },
        "routes": {"chat": {"targets": ["primary", "backup"], "zones": ["z"], "tenants": ["*"]}},
    }
)


def run(
    tmp_path: Path,
    *layers: Any,
    text: str = "hello",
    stream: bool = False,
    call: Any = None,
) -> tuple[PipelineResult, dict[str, Any], MeterLayer]:
    layer = MeterLayer(CONFIG, clock=lambda: NOV)
    stages: dict[str, list[str]] = {"pre": [], "post": []}
    for extra in layers:
        stages[extra.stage].append(extra.name)
    settings = PipelineConfig.model_validate(
        {**stages, "call": "gateway", "finally": ["finops.meter", "audit"]}
    )
    audit = AuditLog(tmp_path / "audit.jsonl")
    pipeline = Pipeline(settings, [*layers, layer, audit], call or DirectCall(MockProvider()))
    ctx = Context(
        request_id="req-1",
        tenant_id="acme",
        principal=contracts.Principal(id="support-app"),
        messages=[Message(role="user", content=text)],
        metadata={"gateway": {"route": "chat"}},
    )

    async def scenario() -> PipelineResult:
        if not stream:
            return await pipeline.run(ctx)
        async with pipeline.stream(ctx) as reply:
            _ = [piece async for piece in reply]
        return reply.result

    result = asyncio.run(scenario())
    record = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    return result, record, layer


def expected(result: PipelineResult) -> str:
    used = result.context.usage
    price = CONFIG.prices["mock-1"]
    return amount_text(cost(price, used.input_tokens, used.output_tokens))


@pytest.mark.parametrize("stream", [False, True])
def test_an_allowed_reply_is_in_the_audit_record(tmp_path: Path, stream: bool) -> None:
    result, record, layer = run(tmp_path, stream=stream)
    assert result.outcome == "allowed" and record["tokens"]["output"] > 0
    assert record["cost"] == {
        "cost": expected(result),
        "currency": "USD",
        "route": None,  # DirectCall isn't the gateway: no model call was counted as routed
        "month": "2026-11",
        "priced": True,
    }
    assert record["caller"] == "support-app"
    assert asyncio.run(layer.store.spent("acme", "2026-11")) == Decimal(expected(result))


def test_a_request_blocked_before_the_model_costs_nothing(tmp_path: Path) -> None:
    result, record, _ = run(tmp_path, BlockAll())
    assert result.outcome == "blocked"
    assert record["cost"]["cost"] == "0" and record["tokens"] == {"input": 0, "output": 0}


@pytest.mark.parametrize("stream", [False, True])
def test_a_reply_blocked_after_the_model_is_counted(tmp_path: Path, stream: bool) -> None:
    result, record, layer = run(tmp_path, BlockReply(), stream=stream)
    assert result.outcome == "blocked"
    assert record["cost"]["cost"] == expected(result) != "0"
    assert asyncio.run(layer.store.spent("acme", "2026-11")) > 0


def test_after_a_fallback_the_answering_model_is_counted(tmp_path: Path) -> None:
    gateway = Gateway(GATEWAY, {"primary": Down(), "backup": MockProvider(name="backup")})
    result, record, _ = run(tmp_path, call=gateway)
    assert record["model"]["attempts"] == 2
    assert record["cost"]["cost"] == expected(result)
    assert record["cost"]["route"] == "chat"


def test_an_unpriced_model_is_flagged_in_the_audit_record(tmp_path: Path) -> None:
    class Other(MockProvider):
        model = "other-1"

    _, record, _ = run(tmp_path, call=DirectCall(Other()))
    assert record["cost"]["cost"] is None and record["cost"]["priced"] is False
    assert record["reasons"]["finops.meter"] == ["unpriced_model"]


def test_a_failing_meter_only_flags(tmp_path: Path) -> None:
    class Broken(InMemorySpend):
        async def add(self, tenant: str, month: str, amount: Decimal) -> None:
            raise RuntimeError("store down")

    layer = MeterLayer(CONFIG, store=Broken(), clock=lambda: NOV)
    settings = PipelineConfig.model_validate({"call": "gateway", "finally": ["finops.meter"]})
    pipeline = Pipeline(settings, [layer], DirectCall(MockProvider()))
    result = asyncio.run(pipeline.run(context(route=None)))
    assert result.outcome == "allowed" and result.reply
    assert result.context.trace[-1].reasons == ("layer_error",)


def test_no_text_reaches_the_cost_record(tmp_path: Path) -> None:
    _, record, _ = run(tmp_path, text="Secret 4711 for Jane")
    assert "4711" not in json.dumps(record) and "Jane" not in json.dumps(record)
