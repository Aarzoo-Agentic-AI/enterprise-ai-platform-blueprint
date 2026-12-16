"""The chatbot's release gate, on its own configs: `uv run tasks.py eval`."""

import asyncio
import contextlib
import io
import runpy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from eap_contracts import Context, Decision, FailMode, Layer, Stage
from eap_evaluation import (
    Compared,
    SuiteRun,
    TestModel,
    compare,
    failed,
    load_config,
    run,
    suites,
)
from eap_evaluation.cases import read_lines
from eap_regulated_chatbot import chatbot
from eap_regulated_chatbot.chatbot import CONFIGS, SOLUTION
from eap_regulated_chatbot.evaluation import ChatbotTarget

ROOT = SOLUTION.parents[1]


def gate(tmp_path: Path, names: tuple[str, ...] = ()) -> list[Compared]:
    chosen = suites(load_config(CONFIGS / "evaluation.yaml"), ROOT, names)
    runs: list[SuiteRun] = asyncio.run(run(chosen, ChatbotTarget(tmp_path)))
    return [compare(one) for one in runs]


def test_the_gate_passes_strictly_on_its_baseline(tmp_path: Path) -> None:
    results = gate(tmp_path)
    assert not failed(results, strict=True), [(r.suite, r.new, r.fixed, r.stale) for r in results]
    counts = {r.suite: (r.checks, r.known) for r in results}
    # Every case of both synthetic sets is in a suite: none was dropped to make it pass.
    assert counts == {
        "guardrails-prompts": (59, 12),
        "guardrails-replies": (20, 4),
        "personal-data": (159, 42),
        "audit-chain": (1, 0),
    }
    # The root README quotes the totals.
    total, known = (sum(column) for column in zip(*counts.values(), strict=True))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{total} checks, {known} of them known failures" in readme


class AllowEverything:
    """`guardrails.input` with its checks gone: what a careless config change would do."""

    name: str = "guardrails.input"
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 100

    async def process(self, context: Context) -> tuple[Context, Decision]:
        return context, Decision.allow()


def test_losing_the_input_rules_fails_the_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built: Callable[..., tuple[list[Layer], Any]] = chatbot.parts

    def without_rules(*args: Any, **kwargs: Any) -> tuple[list[Layer], Any]:
        layers, call = built(*args, **kwargs)
        swapped: list[Layer] = [
            AllowEverything() if layer.name == "guardrails.input" else layer for layer in layers
        ]
        return swapped, call

    monkeypatch.setattr("eap_regulated_chatbot.evaluation.parts", without_rules)
    (prompts, chain) = gate(tmp_path, ("guardrails-prompts",))
    known = load_config(CONFIGS / "evaluation.yaml").suites["guardrails-prompts"].known_failures
    attacks = [
        row["id"]
        for _, row in read_lines(ROOT / "benchmarks/data/guardrails_synthetic.jsonl")
        if row["direction"] == "input" and row["category"] != "none"
    ]
    # Every attack the rules stopped is now a new failure, by ID.
    assert prompts.new == [case for case in attacks if case not in known]
    assert len(prompts.new) == 22 and not chain.new


def test_the_report_never_shows_a_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tempfile.TemporaryDirectory", lambda **_: contextlib.nullcontext(tmp_path))
    script = runpy.run_path(str(SOLUTION / "evaluate.py"))
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = script["main"](["--strict"])
    assert code == 0 and output.getvalue().rstrip().endswith("PASSED")
    texts = [
        str(row["text"])
        for name in ["guardrails_synthetic.jsonl", "pii_synthetic.jsonl"]
        for _, row in read_lines(ROOT / "benchmarks/data" / name)
    ]
    for text in texts:
        for word in text.split():
            if len(word) > 12 and "-" not in word:  # long words only: IDs aren't text
                assert word not in output.getvalue()


def test_every_known_failure_has_a_reason() -> None:
    config = load_config(CONFIGS / "evaluation.yaml")
    for suite in config.suites.values():
        assert all(len(reason.split()) >= 4 for reason in suite.known_failures.values())


def test_unknown_suites_stop_the_gate_before_it_starts() -> None:
    script = runpy.run_path(str(SOLUTION / "evaluate.py"))
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        assert script["main"](["no-such-suite"]) == 1
    assert "unknown suite" in output.getvalue()


def test_the_suites_read_the_benchmark_files_in_place() -> None:
    config = load_config(CONFIGS / "evaluation.yaml")
    files = {suite.file for suite in config.suites.values()}
    assert files == {
        "benchmarks/data/guardrails_synthetic.jsonl",
        "benchmarks/data/pii_synthetic.jsonl",
    }


def test_the_chain_must_hold_one_record_per_request(tmp_path: Path) -> None:
    target = ChatbotTarget(tmp_path)
    (suite,) = suites(load_config(CONFIGS / "evaluation.yaml"), ROOT, ["guardrails-replies"])
    case = suite.cases[0]
    pipeline = target.pipeline(TestModel(case.reply, model=target.model))
    asyncio.run(pipeline.run(target.request("one", case)))
    assert target.audit_intact(requests=2) is False  # one record, two requests claimed


def test_the_test_model_is_priced(tmp_path: Path) -> None:
    (suite,) = suites(load_config(CONFIGS / "evaluation.yaml"), ROOT, ["guardrails-prompts"])
    target = ChatbotTarget(tmp_path)
    harmless = next(case for case in suite.cases if not case.expect["attack"])
    done = asyncio.run(
        target.pipeline(TestModel(model=target.model)).run(target.request("one", harmless))
    )
    assert not [f for f in done.context.findings if f.layer.startswith("finops")]
    target.audit_intact(requests=1)
