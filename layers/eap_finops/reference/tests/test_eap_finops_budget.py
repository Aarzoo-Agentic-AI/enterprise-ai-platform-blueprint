"""finops.budget_check: budgets per tenant and month, with the meter, over HTTP, and in SQLite."""

import asyncio
import importlib.util
import json
import threading
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

import eap_contracts as contracts
from eap_contracts import Action, Context, Decision, Message
from eap_finops import (
    BudgetCheckLayer,
    FinopsConfig,
    InMemorySpend,
    MeterLayer,
    load_layers,
)
from eap_gateway import AdmitLayer, Gateway, GatewayConfig, InMemoryLimiter
from eap_gateway.keys import Caller, InMemoryKeys, hash_key
from eap_gateway.service import create_app
from eap_pipeline import AuditLog, DirectCall, Pipeline, PipelineConfig, PipelineResult
from eap_provider_mock import MockProvider

EXAMPLES = Path(__file__).parents[1] / "examples"
NOV = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
ONE_REQUEST = Decimal("0.000013")  # "hello": 2 input and 8 output tokens at these prices


def config(**budgets: Any) -> FinopsConfig:
    return FinopsConfig.model_validate(
        {
            "currency": "USD",
            "prices_as_of": "2026-11-25",
            "prices": {"mock-1": {"input": "0.50", "output": "1.50"}},
            "budgets": budgets or {"tenants": {"acme": {"monthly": "100", "warn_at": "0.8"}}},
        }
    )


def context(tenant: str = "acme") -> Context:
    return Context(
        request_id="req-1",
        tenant_id=tenant,
        messages=[Message(role="user", content="Secret 4711")],
    )


def check(
    spent: str = "0",
    tenant: str = "acme",
    settings: FinopsConfig | None = None,
    month: str = "2026-11",
) -> tuple[Context, Decision]:
    store = InMemorySpend()
    asyncio.run(store.add("acme", month, Decimal(spent)))
    layer = BudgetCheckLayer(settings or config(), store, clock=lambda: NOV)
    return asyncio.run(layer.process(context(tenant)))


# The check


def test_follows_the_layer_interface() -> None:
    layer = BudgetCheckLayer(config())
    assert isinstance(layer, contracts.Layer)
    assert (layer.name, layer.stage, layer.fail_mode, layer.timeout_ms) == (
        "finops.budget_check",
        "pre",
        "closed",
        100,
    )
    assert BudgetCheckLayer(config(), fail_mode="open").fail_mode == "open"


@pytest.mark.parametrize(
    ("spent", "action", "reasons"),
    [
        ("0", Action.ALLOW, ()),
        ("0.0000001", Action.ALLOW, ()),  # plain digits, never "1E-7"
        ("79.9999999", Action.ALLOW, ()),
        ("80", Action.FLAG, ("budget_warning",)),  # warn_at 0.8 of 100
        ("99.9999999", Action.FLAG, ("budget_warning",)),
        ("100", Action.BLOCK, ("budget_exceeded",)),
        ("250", Action.BLOCK, ("budget_exceeded",)),
    ],
)
def test_spend_against_the_budget(spent: str, action: Action, reasons: tuple[str, ...]) -> None:
    ctx, decision = check(spent)
    assert (decision.action, decision.reasons) == (action, reasons)
    assert [finding.kind for finding in ctx.findings] == list(reasons)
    assert ctx.metadata["finops.budget_check"] == {
        "spent": spent,
        "budget": "100",
        "month": "2026-11",
    }


def test_the_reason_is_the_shared_one() -> None:
    _, decision = check("100")
    assert decision.reasons == (contracts.BUDGET_EXCEEDED,)


def test_a_budget_of_zero_blocks_everything() -> None:
    settings = config(tenants={"acme": {"monthly": "0"}})
    assert check(settings=settings)[1].blocks


def test_without_a_budget_the_tenant_is_not_checked() -> None:
    ctx, decision = check("1000", tenant="acme", settings=config(tenants={}))
    assert decision.action is Action.ALLOW and "finops.budget_check" not in ctx.metadata


def test_unlisted_tenants_get_the_default() -> None:
    settings = config(default={"monthly": "10"}, tenants={"acme": {"monthly": "100"}})
    store = InMemorySpend()
    asyncio.run(store.add("beta", "2026-11", Decimal("10")))
    asyncio.run(store.add("acme", "2026-11", Decimal("10")))
    layer = BudgetCheckLayer(settings, store, clock=lambda: NOV)
    assert asyncio.run(layer.process(context("beta")))[1].blocks
    assert not asyncio.run(layer.process(context("acme")))[1].blocks


def test_a_new_month_starts_from_zero() -> None:
    ctx, decision = check("100", month="2026-10")
    assert decision.action is Action.ALLOW and ctx.metadata["finops.budget_check"]["spent"] == "0"


def test_the_month_is_the_clock_s_month_in_utc() -> None:
    store = InMemorySpend()
    asyncio.run(store.add("acme", "2026-11", Decimal("100")))
    early_december_in_berlin = datetime(2026, 12, 1, 0, 30, tzinfo=timezone(timedelta(hours=1)))
    layer = BudgetCheckLayer(config(), store, clock=lambda: early_december_in_berlin)
    ctx, decision = asyncio.run(layer.process(context()))
    assert decision.blocks and ctx.metadata["finops.budget_check"]["month"] == "2026-11"
    layer = BudgetCheckLayer(config(), store, clock=lambda: datetime(2026, 12, 1, tzinfo=UTC))
    assert not asyncio.run(layer.process(context()))[1].blocks


def test_one_tenant_cannot_use_up_another_tenants_budget() -> None:
    settings = config(default={"monthly": "100"})
    assert not check("100", tenant="beta", settings=settings)[1].blocks


def test_no_text_reaches_the_record() -> None:
    ctx, _ = check("90")
    assert "4711" not in json.dumps(ctx.metadata)


# With the meter, through the pipeline


class Down(InMemorySpend):
    async def spent(self, tenant: str, month: str) -> Decimal:
        raise RuntimeError("store down")


def pipeline(
    tmp_path: Path, budget_check: BudgetCheckLayer, meter: MeterLayer
) -> tuple[Pipeline, Path]:
    settings = PipelineConfig.model_validate(
        {"pre": ["finops.budget_check"], "call": "gateway", "finally": ["finops.meter", "audit"]}
    )
    audit = tmp_path / "audit.jsonl"
    return Pipeline(
        settings, [budget_check, meter, AuditLog(audit)], DirectCall(MockProvider())
    ), audit


def run(target: Pipeline, request_id: str = "req-1") -> PipelineResult:
    ctx = Context(
        request_id=request_id, tenant_id="acme", messages=[Message(role="user", content="hello")]
    )
    return asyncio.run(target.run(ctx))


def tiny(tmp_path: Path, budget: str) -> Path:
    path = tmp_path / "finops.yaml"
    path.write_text(
        "finops:\n  currency: USD\n  prices_as_of: 2026-11-25\n"
        "  prices: {mock-1: {input: 0.50, output: 1.50}}\n"
        f"  budgets: {{tenants: {{acme: {{monthly: {budget}}}}}}}\n",
        encoding="utf-8",
    )
    return path


def test_load_layers_share_one_store(tmp_path: Path) -> None:
    budget_check, meter = load_layers(EXAMPLES / "finops.yaml")
    assert budget_check.store is meter.store
    store = InMemorySpend()
    budget_check, meter = load_layers(EXAMPLES / "finops.yaml", store=store)
    assert budget_check.store is meter.store is store


def test_the_meter_s_spend_stops_the_next_request(tmp_path: Path) -> None:
    target, audit = pipeline(tmp_path, *load_layers(tiny(tmp_path, "0.00001")))
    first, second = run(target, "req-1"), run(target, "req-2")
    assert first.outcome == "allowed"
    assert second.outcome == "blocked" and second.context.usage.output_tokens == 0
    records = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
    assert [record["cost"]["cost"] for record in records] == [str(ONE_REQUEST), "0"]
    assert records[1]["reasons"] == {"finops.budget_check": ["budget_exceeded"]}


def test_a_warning_is_in_the_audit_record(tmp_path: Path) -> None:
    target, audit = pipeline(tmp_path, *load_layers(tiny(tmp_path, "0.000015")))
    run(target, "req-1")
    assert run(target, "req-2").outcome == "allowed"  # 0.000013 of 0.000015 is over 0.8
    record = json.loads(audit.read_text(encoding="utf-8").splitlines()[-1])
    assert record["reasons"]["finops.budget_check"] == ["budget_warning"]


def test_requests_at_the_same_time_may_overshoot_but_are_all_counted(tmp_path: Path) -> None:
    store = InMemorySpend()
    target, _ = pipeline(tmp_path, *load_layers(tiny(tmp_path, "0.00001"), store=store))

    async def together() -> list[PipelineResult]:
        requests = [
            Context(
                request_id=f"req-{n}",
                tenant_id="acme",
                messages=[Message(role="user", content="hello")],
            )
            for n in range(5)
        ]
        return list(await asyncio.gather(*(target.run(ctx) for ctx in requests)))

    results = asyncio.run(together())
    allowed = sum(result.outcome == "allowed" for result in results)
    assert allowed >= 1  # at least the first; the others may pass the check before any cost
    spent = asyncio.run(store.spent("acme", results[0].context.metadata["finops.meter"]["month"]))
    assert spent == allowed * ONE_REQUEST  # nothing that ran is lost
    assert run(target, "req-after").outcome == "blocked"


@pytest.mark.parametrize(("fail_mode", "outcome"), [("closed", "blocked"), ("open", "allowed")])
def test_a_spend_store_outage(tmp_path: Path, fail_mode: Any, outcome: str) -> None:
    settings = config()
    store = Down()
    layer = BudgetCheckLayer(settings, store, fail_mode=fail_mode)
    target, _ = pipeline(tmp_path, layer, MeterLayer(settings, InMemorySpend()))
    result = run(target)
    assert result.outcome == outcome
    assert result.context.trace[0].reasons == ("layer_error",)


# Over HTTP

KEY = "key-acme"
GATEWAY = GatewayConfig.model_validate(
    {
        "default_route": "chat",
        "targets": {"primary": {"zone": "z", "timeout_ms": 5000}},
        "routes": {"chat": {"targets": ["primary"], "zones": ["z"], "tenants": ["acme"]}},
    }
)


def ask(tmp_path: Path, budget: str, times: int, stream: bool = False) -> list[httpx.Response]:
    budget_check, meter = load_layers(tiny(tmp_path, budget))
    target = Pipeline(
        PipelineConfig.model_validate(
            {
                "pre": ["gateway.admit", "finops.budget_check"],
                "call": "gateway",
                "finally": ["finops.meter", "audit"],
            }
        ),
        [
            AdmitLayer(GATEWAY, InMemoryLimiter(100)),
            budget_check,
            meter,
            AuditLog(tmp_path / "audit.jsonl"),
        ],
        Gateway(GATEWAY, {"primary": MockProvider()}),
    )
    keys = InMemoryKeys({hash_key(KEY): Caller(tenant_id="acme", principal_id="app")})
    app = create_app(target, GATEWAY, keys)
    body = {"model": "chat", "messages": [{"role": "user", "content": "hello"}], "stream": stream}

    async def go() -> list[httpx.Response]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            headers = {"authorization": f"Bearer {KEY}"}
            return [
                await client.post("/v1/chat/completions", json=body, headers=headers)
                for _ in range(times)
            ]

    return asyncio.run(go())


@pytest.mark.parametrize("stream", [False, True])
def test_over_http_a_used_up_budget_is_429_insufficient_quota(tmp_path: Path, stream: bool) -> None:
    first, second = ask(tmp_path, "0.00001", 2, stream=stream)
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.headers["x-should-retry"] == "false"
    error = second.json()["error"]
    assert error["code"] == "insufficient_quota" and error["param"] is None
    assert not any(digit in error["message"] for digit in "0123456789")  # no amounts
    record = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert record["caller"] == "app" and record["cost"]["cost"] == "0"


def test_over_http_a_warning_still_answers(tmp_path: Path) -> None:
    responses = ask(tmp_path, "0.000015", 2)
    assert [response.status_code for response in responses] == [200, 200]
    record = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert record["reasons"]["finops.budget_check"] == ["budget_warning"]


# The SQLite spend store example


def sqlite_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sqlite_spend", EXAMPLES / "sqlite_spend.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_two_sqlite_stores_on_one_file_see_each_other(tmp_path: Path) -> None:
    store = sqlite_module().SqliteSpend
    one, two = store(tmp_path / "spend.db"), store(tmp_path / "spend.db")
    asyncio.run(one.add("acme", "2026-11", Decimal("0.0000445")))
    asyncio.run(two.add("acme", "2026-11", Decimal("1")))
    assert asyncio.run(one.spent("acme", "2026-11")) == Decimal("1.0000445")
    assert asyncio.run(two.spent("acme", "2026-12")) == 0
    assert asyncio.run(two.spent("beta", "2026-11")) == 0
    one.close()
    two.close()
    reopened = store(tmp_path / "spend.db")
    assert asyncio.run(reopened.spent("acme", "2026-11")) == Decimal("1.0000445")
    reopened.close()


def test_sqlite_additions_at_the_same_time_add_up_exactly(tmp_path: Path) -> None:
    store = sqlite_module().SqliteSpend
    stores = [store(tmp_path / "spend.db") for _ in range(4)]

    def work(target: Any) -> None:
        for _ in range(50):
            asyncio.run(target.add("acme", "2026-11", Decimal("0.0000001")))

    threads = [threading.Thread(target=work, args=(s,)) for s in stores for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert asyncio.run(stores[0].spent("acme", "2026-11")) == Decimal("0.0000400")
    for s in stores:
        s.close()


def test_sqlite_refuses_a_negative_amount_and_keeps_the_total(tmp_path: Path) -> None:
    spend = sqlite_module().SqliteSpend(tmp_path / "spend.db")
    asyncio.run(spend.add("acme", "2026-11", Decimal("2")))
    with pytest.raises(ValueError, match="never negative"):
        asyncio.run(spend.add("acme", "2026-11", Decimal("-1")))
    assert asyncio.run(spend.spent("acme", "2026-11")) == Decimal("2")
    spend.close()


def test_the_sqlite_store_works_with_the_layers(tmp_path: Path) -> None:
    spend = sqlite_module().SqliteSpend(tmp_path / "spend.db")
    target, _ = pipeline(tmp_path, *load_layers(tiny(tmp_path, "0.00001"), store=spend))
    assert run(target, "req-1").outcome == "allowed"
    assert run(target, "req-2").outcome == "blocked"
    spend.close()
