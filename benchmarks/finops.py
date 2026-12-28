"""Check FinOps costs against prices worked out by hand, and measure the time it adds.

`uv run tasks.py bench finops`. Synthetic requests and the example prices only; no dataset.
How it is measured is in README.md; the published numbers are in results/finops.md.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import json
import logging
import os
import platform
import sys
import tempfile
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from gateway import CONFIG as GATEWAY
from gateway import (
    Step,
    Times,
    added,
    context,
    make_gateway,
    make_pipeline,
    measure,
    server,
    table,
)

from eap_contracts import (
    Completion,
    Context,
    Decision,
    FailMode,
    Message,
    Stage,
    StreamChunk,
    ToolSpec,
    Usage,
)
from eap_finops import BudgetCheckLayer, FinopsConfig, InMemorySpend, MeterLayer, SpendStore
from eap_gateway import AdmitLayer, InMemoryLimiter
from eap_gateway.keys import new_key
from eap_pipeline import AuditLog, DirectCall, Pipeline, PipelineConfig

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "finops.md"
SQLITE_EXAMPLE = (
    HERE.parent / "layers" / "eap_finops" / "reference" / "examples" / "sqlite_spend.py"
)
ROUNDS = 2000
WARM_UP = 200
MONTH_REQUESTS = 10_000
AT_ONCE = 20

# Fixed before the first run. Example prices, not any vendor's.
CONFIG = FinopsConfig.model_validate(
    {
        "currency": "USD",
        "prices_as_of": "2026-11-25",
        "prices": {
            "mock-1": {"input": "0.50", "output": "1.50"},
            "example-large": {"input": "3.00", "output": "15.00"},
        },
        "budgets": {
            "tenants": {
                "acme": {"monthly": "1000000000"},  # never reached in the timing runs
                "small": {"monthly": "0.0002", "warn_at": "0.8"},
            }
        },
    }
)


# Costs, worked out by hand


@dataclass(frozen=True)
class Case:
    title: str
    model: str
    input_tokens: int
    output_tokens: int
    working: str
    """The arithmetic, by hand: tokens times the price per million."""
    expected: str | None
    """The cost by hand, or None for a model without a price."""
    path: str = "allowed"
    """allowed, blocked_before (no model call), or blocked_after (the reply is withheld)."""


CASES = [
    Case("A short chat request", "mock-1", 56, 11, "56 × 0.50 + 11 × 1.50 = 44.50", "0.0000445"),
    Case("One input token", "mock-1", 1, 0, "1 × 0.50 = 0.50", "0.0000005"),
    Case("One output token", "mock-1", 0, 1, "1 × 1.50 = 1.50", "0.0000015"),
    Case(
        "A million tokens of each",
        "mock-1",
        1_000_000,
        1_000_000,
        "1,000,000 × 0.50 + 1,000,000 × 1.50 = 2,000,000",
        "2",
    ),
    Case(
        "A larger model",
        "example-large",
        1200,
        350,
        "1,200 × 3.00 + 350 × 15.00 = 8,850",
        "0.00885",
    ),
    Case(
        "A long document on the larger model",
        "example-large",
        128_000,
        4096,
        "128,000 × 3.00 + 4,096 × 15.00 = 445,440",
        "0.44544",
    ),
    Case("A model without a price", "other-1", 10, 10, "no price: flagged, not 0", None),
    Case("Blocked before the model", "mock-1", 56, 11, "no model call", "0", "blocked_before"),
    Case(
        "A reply blocked after the model",
        "mock-1",
        20,
        30,
        "20 × 0.50 + 30 × 1.50 = 55",
        "0.000055",
        "blocked_after",
    ),
]

# The tenant "small": a budget of 0.0002, a warning from 0.8 of it (0.00016), and every
# request costs 0.0000445. Spend before request n is (n - 1) × 0.0000445.
BUDGET_RUN = [
    ("0", "allow"),
    ("0.0000445", "allow"),
    ("0.000089", "allow"),
    ("0.0001335", "allow"),
    ("0.000178", "flag"),  # 0.000178 ≥ 0.00016
    ("0.0002225", "block"),  # 0.0002225 ≥ 0.0002
    ("0.0002225", "block"),  # a blocked request costs nothing
    ("0.0002225", "block"),
]


class Fixed:
    """A model that reports the given tokens, after an optional pause."""

    name: str = "fixed"

    def __init__(self, model: str, input_tokens: int, output_tokens: int, pause_s: float = 0):
        self.model = model
        self._usage = Usage(
            input_tokens=input_tokens, output_tokens=output_tokens, model=model, provider="fixed"
        )
        self._pause = pause_s

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        if self._pause:
            await asyncio.sleep(self._pause)
        return Completion(text="ok", usage=self._usage)

    async def stream(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> AsyncGenerator[StreamChunk, None]:
        yield StreamChunk(text="ok", usage=self._usage)


class Block:
    """Blocks every request: before the model in `pre`, or the reply in `post`."""

    fail_mode: FailMode = "closed"
    timeout_ms: int = 1000

    def __init__(self, stage: Stage) -> None:
        self.stage = stage
        self.name = f"block_{stage}"

    async def process(self, context: Context) -> tuple[Context, Decision]:
        return context, Decision.block("policy")


def finops_pipeline(
    provider: Fixed, store: SpendStore, audit: Path, path: str = "allowed"
) -> Pipeline:
    extra = {"blocked_before": Block("pre"), "blocked_after": Block("post")}.get(path)
    stages: dict[str, list[str]] = {"pre": ["finops.budget_check"], "post": []}
    if extra:
        stages[extra.stage].append(extra.name)
    settings = PipelineConfig.model_validate(
        {**stages, "call": "gateway", "finally": ["finops.meter", "audit"]}
    )
    layers: list[Any] = [
        BudgetCheckLayer(CONFIG, store),
        MeterLayer(CONFIG, store),
        AuditLog(audit),
    ]
    return Pipeline(settings, [*layers, *([extra] if extra else [])], DirectCall(provider))


def request(tenant: str = "acme", number: int = 0) -> Context:
    return Context(
        request_id=f"req-{number}",
        tenant_id=tenant,
        messages=[Message(role="user", content="Why was I charged $40?")],
    )


def last_record(audit: Path) -> dict[str, Any]:
    record: dict[str, Any] = json.loads(audit.read_text(encoding="utf-8").splitlines()[-1])
    return record


async def check_costs(folder: Path) -> list[tuple[Case, str | None, bool]]:
    """Each case through the real pipeline; the cost as the audit record has it."""
    results = []
    for number, case in enumerate(CASES):
        audit = folder / f"cost-{number}.jsonl"
        provider = Fixed(case.model, case.input_tokens, case.output_tokens)
        await finops_pipeline(provider, InMemorySpend(), audit, case.path).run(request())
        cost = last_record(audit)["cost"]
        results.append((case, cost["cost"], cost["priced"]))
    return results


async def month_total(folder: Path) -> tuple[Decimal, float]:
    """The spend after many short requests, and what adding floats would have given."""
    store = InMemorySpend()
    pipeline = finops_pipeline(Fixed("mock-1", 56, 11), store, folder / "month.jsonl")
    for number in range(MONTH_REQUESTS):
        await pipeline.run(request(number=number))
    month = last_record(folder / "month.jsonl")["cost"]["month"]
    floats = 0.0
    for _ in range(MONTH_REQUESTS):
        floats += 56 * 0.50 / 1e6 + 11 * 1.50 / 1e6
    return await store.spent("acme", month), floats


async def budget_run(folder: Path) -> list[tuple[str, str]]:
    """One request at a time for the tenant "small": spend before each one, and the check."""
    store = InMemorySpend()
    pipeline = finops_pipeline(Fixed("mock-1", 56, 11), store, folder / "budget.jsonl")
    seen = []
    for number in range(len(BUDGET_RUN)):
        result = await pipeline.run(request("small", number))
        step = next(s for s in result.context.trace if s.layer == "finops.budget_check")
        spent = result.context.metadata["finops.budget_check"]["spent"]
        seen.append((spent, step.action.value))
    return seen


async def at_once(folder: Path) -> tuple[int, Decimal]:
    """Requests that all pass the check before any of them is metered: the overshoot."""
    store = InMemorySpend()
    slow = Fixed("mock-1", 56, 11, pause_s=0.02)
    pipeline = finops_pipeline(slow, store, folder / "at-once.jsonl")
    results = await asyncio.gather(*(pipeline.run(request("small", n)) for n in range(AT_ONCE)))
    allowed = sum(result.outcome == "allowed" for result in results)
    month = results[0].context.metadata["finops.meter"]["month"]
    return allowed, await store.spent("small", month)


# Time added


def sqlite_store(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location("sqlite_spend", SQLITE_EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SqliteSpend(path)


def with_finops(store: SpendStore) -> Pipeline:
    """The gateway benchmark's pipeline, with both FinOps layers added."""
    settings = PipelineConfig.model_validate(
        {
            "pre": ["gateway.admit", "finops.budget_check"],
            "call": "gateway",
            "finally": ["finops.meter"],
        }
    )
    admit = AdmitLayer(GATEWAY, InMemoryLimiter(GATEWAY.requests_per_minute))
    layers: list[Any] = [admit, BudgetCheckLayer(CONFIG, store), MeterLayer(CONFIG, store)]
    return Pipeline(settings, layers, make_gateway())


def library_steps(sqlite: SpendStore) -> dict[str, Step]:
    memory = InMemorySpend()
    plain, in_memory, in_sqlite = (
        make_pipeline(gateway=True),
        with_finops(memory),
        with_finops(sqlite),
    )
    checks = {
        "memory": BudgetCheckLayer(CONFIG, memory),
        "sqlite": BudgetCheckLayer(CONFIG, sqlite),
    }
    meters = {"memory": MeterLayer(CONFIG, memory), "sqlite": MeterLayer(CONFIG, sqlite)}
    priced = Usage(input_tokens=56, output_tokens=11, model="mock-1", attempts=1)

    def run(pipeline: Pipeline) -> Step:
        async def step() -> None:
            assert (await pipeline.run(context())).outcome == "allowed"

        return step

    def check(store: str) -> Step:
        async def step() -> None:
            assert not (await checks[store].process(context()))[1].blocks

        return step

    def meter(store: str) -> Step:
        async def step() -> None:
            await meters[store].process(context().model_copy(update={"usage": priced}))

        return step

    return {
        "Pipeline with admission and gateway": run(plain),
        "The same with FinOps, spend in memory": run(in_memory),
        "The same with FinOps, spend in SQLite": run(in_sqlite),
        "Budget check alone, in memory": check("memory"),
        "Meter alone, in memory": meter("memory"),
        "Budget check alone, SQLite": check("sqlite"),
        "Meter alone, SQLite": meter("sqlite"),
    }


@contextlib.asynccontextmanager
async def http_steps() -> AsyncIterator[dict[str, Step]]:
    key = new_key()
    body = {"model": "chat", "messages": [{"role": "user", "content": "Why was I charged $40?"}]}
    path = "/v1/chat/completions"
    with server(key) as plain, server(key, with_finops(InMemorySpend())) as metered:
        headers = {"Authorization": f"Bearer {key}"}
        async with (
            httpx.AsyncClient(base_url=plain, headers=headers, trust_env=False) as without,
            httpx.AsyncClient(base_url=metered, headers=headers, trust_env=False) as with_it,
        ):

            async def whole() -> None:
                assert (await without.post(path, json=body)).status_code == 200

            async def whole_with_finops() -> None:
                assert (await with_it.post(path, json=body)).status_code == 200

            yield {
                "HTTP service, whole reply": whole,
                "HTTP service with FinOps, whole reply": whole_with_finops,
            }


async def measure_all(rounds: int, warm_up: int, folder: Path) -> tuple[Times, Times]:
    sqlite = sqlite_store(folder / "spend.db")
    try:
        library = await measure(library_steps(sqlite), rounds, warm_up)
    finally:
        sqlite.close()
    async with http_steps() as steps:
        return library, await measure(steps, rounds, warm_up)


# The report


def checked_lines(
    costs: list[tuple[Case, str | None, bool]],
    month: tuple[Decimal, float],
    budget: list[tuple[str, str]],
) -> list[str]:
    """The part that is the same on every run and computer; a test compares it with the code."""
    lines = [
        "## Costs against prices worked out by hand",
        "",
        "Each request goes through the real pipeline; the cost is read from its audit record.",
        "Prices per million tokens: `mock-1` 0.50 in, 1.50 out; `example-large` 3.00 in,",
        "15.00 out. Example values, not any vendor's.",
        "",
        "| Request | Model | Tokens in / out | By hand (per million) | Expected | Audit record"
        " | Same |",
        "|---|---|---|---|---|---|---|",
    ]
    for case, got, priced in costs:
        expected = case.expected if case.expected is not None else "null, unpriced"
        shown = got if priced else f"{got if got is not None else 'null'}, unpriced"
        same = "yes" if (got == case.expected and priced == (case.expected is not None)) else "NO"
        tokens = f"{case.input_tokens:,} / {case.output_tokens:,}"
        lines.append(
            f"| {case.title} | `{case.model}` | {tokens} | {case.working} | {expected} "
            f"| {shown} | {same} |"
        )
    exact, floats = month
    expected_total = Decimal("0.0000445") * MONTH_REQUESTS
    lines += [
        "",
        "## A month of small requests",
        "",
        "| Requests | Expected | Spend store | Same | Adding floats instead |",
        "|---|---|---|---|---|",
        f"| {MONTH_REQUESTS:,} × 0.0000445 | {expected_total.normalize()} | {exact.normalize()} "
        f"| {'yes' if exact == expected_total else 'NO'} | {floats!r} |",
        "",
        "## A budget, one request at a time",
        "",
        "Budget 0.0002, warning from 0.8 of it (0.00016); each request costs 0.0000445.",
        "",
        "| Request | Spent before it | Expected | Budget check | Same |",
        "|---|---|---|---|---|",
    ]
    for number, ((want_spent, want), (spent, got)) in enumerate(
        zip(BUDGET_RUN, budget, strict=True), start=1
    ):
        same = "yes" if (spent, got) == (want_spent, want) else "NO"
        lines.append(f"| {number} | {spent} | {want} | {got} | {same} |")
    return lines


def report(
    checked: list[str], overshoot: tuple[int, Decimal], library: Times, http: Times, rounds: int
) -> str:
    versions = f"Python {platform.python_version()}, {platform.system()}, {os.cpu_count()} cores"
    both = {**library, **http}
    allowed, spent = overshoot
    budget = CONFIG.budgets.tenants["small"].monthly
    lines = [
        "# FinOps: costs checked, and time added",
        "",
        "Written by `uv run tasks.py bench finops --write`. Don't edit it by hand. How it is",
        "measured, and its limits: [README.md](../README.md#how-finops-is-measured).",
        "",
        *checked,
        "",
        "## Requests at the same time",
        "",
        f"{AT_ONCE} requests for the tenant with the 0.0002 budget, sent together, with a model",
        "that takes 20 ms. All of them pass the check before the first one is metered.",
        "",
        "| Requests | Allowed | Spent after | Budget | Over by |",
        "|---|---|---|---|---|",
        f"| {AT_ONCE} | {allowed} | {spent.normalize()} | {budget.normalize()} "
        f"| {max(spent - budget, Decimal(0)).normalize()} |",
        "",
        "## Time added by FinOps",
        "",
        f"Measured on one computer: {versions}. {rounds} requests each, one at a time.",
        "The difference between the two medians (p50), and between the two 95th percentiles (p95).",
        "",
        "| | Compared with | p50 | p95 |",
        "|---|---|---|---|",
        added(both, "The same with FinOps, spend in memory", "Pipeline with admission and gateway"),
        added(both, "The same with FinOps, spend in SQLite", "Pipeline with admission and gateway"),
        added(both, "HTTP service with FinOps, whole reply", "HTTP service, whole reply"),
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


async def run_all(rounds: int, warm_up: int) -> str:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        checked = checked_lines(
            await check_costs(folder), await month_total(folder), await budget_run(folder)
        )
        overshoot = await at_once(folder)
        library, http = await measure_all(rounds, warm_up, folder)
    return report(checked, overshoot, library, http, rounds)


def main(args: list[str]) -> None:
    logging.getLogger("eap_gateway").setLevel(logging.CRITICAL)
    text = asyncio.run(run_all(ROUNDS, WARM_UP))
    print(text)
    if "--write" in args:
        RESULTS.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
