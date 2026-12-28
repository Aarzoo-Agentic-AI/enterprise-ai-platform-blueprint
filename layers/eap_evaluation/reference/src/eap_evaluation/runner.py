"""The offline runner: every case through a solution's pipeline, with a test model.

A solution passes a `Target` that builds its pipeline from its own configs. Each case gets a
new pipeline, so rate limits and budgets left by earlier cases never decide a later one. The
target keeps one audit chain for the run and says at the end whether it verifies.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from eap_contracts import Completion, Context, Message, ToolSpec, Usage
from eap_evaluation.cases import SOURCES, Case, CaseSource
from eap_evaluation.checks import CHECKS, Check, Outcome, Result
from eap_evaluation.config import EvaluationConfig, data_file

AUDIT_SUITE = "audit-chain"


class TestModel:
    """Records the messages it gets, and answers with the case's reply, or echoes the last one."""

    __test__ = False  # not a pytest class

    def __init__(self, reply: str | None = None, name: str = "test", model: str = "test") -> None:
        self.name = name
        self.model = model
        self.reply = reply
        self.received: list[Message] = []

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()
    ) -> Completion:
        self.received.extend(messages)
        text = self.reply if self.reply is not None else (messages[-1].content if messages else "")
        tokens = sum(len(message.content) // 4 + 1 for message in messages)
        usage = Usage(
            input_tokens=tokens, output_tokens=len(text) // 4, provider=self.name, model=self.model
        )
        return Completion(text=text, usage=usage)


class PipelineResult(Protocol):
    @property
    def outcome(self) -> str: ...

    @property
    def reply(self) -> str: ...

    @property
    def context(self) -> Context: ...


class Runs(Protocol):
    async def run(self, context: Context) -> PipelineResult: ...


class Target(Protocol):
    """The solution under test."""

    @property
    def model(self) -> str:
        """The model name the test model reports, one the solution prices, so FinOps meters it."""
        ...

    def pipeline(self, model: TestModel) -> Runs:
        """A new pipeline from the solution's configs, calling `model` for every route."""
        ...

    def request(self, request_id: str, case: Case) -> Context:
        """The case as the solution's backend sends a request."""
        ...

    def audit_intact(self, requests: int) -> bool:
        """After the run: the chain verifies and holds one record per request."""
        ...


@dataclass(frozen=True)
class Suite:
    name: str
    cases: list[Case]
    checks: list[Check]
    known_failures: Mapping[str, str]


@dataclass(frozen=True)
class SuiteRun:
    name: str
    outcomes: list[Outcome]
    known_failures: Mapping[str, str]
    errors: Mapping[str, str]
    """Case ID: the error's type, for cases that couldn't be sent."""


def suites(
    config: EvaluationConfig,
    root: Path,
    names: Sequence[str] = (),
    sources: Mapping[str, CaseSource] | None = None,
    checks: Mapping[str, Check] | None = None,
) -> list[Suite]:
    """Read the chosen suites (all without `names`) before anything is sent."""
    known_sources = {**SOURCES, **(sources or {})}
    known_checks = {**CHECKS, **(checks or {})}
    unknown = sorted(set(names) - config.suites.keys())
    if unknown:
        raise ValueError(f"unknown suite: {', '.join(unknown)} (known: {', '.join(config.suites)})")
    chosen = []
    for name, suite in config.suites.items():
        if names and name not in names:
            continue
        source = known_sources.get(suite.source)
        if source is None:
            raise ValueError(f"suite {name}: unknown source {suite.source}")
        check_names = suite.checks if suite.checks is not None else source.checks
        missing = sorted(set(check_names) - known_checks.keys())
        if missing:
            raise ValueError(f"suite {name}: unknown check {', '.join(missing)}")
        cases = source.cases(data_file(root, suite.file), suite.settings)
        if not cases:
            raise ValueError(f"suite {name}: no cases")
        chosen.append(
            Suite(name, cases, [known_checks[c] for c in check_names], suite.known_failures)
        )
    return chosen


async def run(chosen: Sequence[Suite], target: Target) -> list[SuiteRun]:
    """Each case in order, through a new pipeline; then the audit chain."""
    runs, requests = [], 0
    for suite in chosen:
        outcomes: list[Outcome] = []
        errors: dict[str, str] = {}
        for case in suite.cases:
            model = TestModel(case.reply, model=target.model)
            requests += 1
            try:
                pipeline = target.pipeline(model)
                done = await pipeline.run(target.request(f"eval-{suite.name}-{case.id}", case))
            except Exception as error:  # a case that can't be sent fails all its checks
                errors[case.id] = type(error).__name__
                outcomes += [Outcome(i, False) for check in suite.checks for i in check.ids(case)]
                continue
            result = Result(done.outcome, done.reply, done.context, tuple(model.received))
            for check in suite.checks:
                outcomes += check.run(case, result)
        runs.append(SuiteRun(suite.name, outcomes, suite.known_failures, errors))
    intact = target.audit_intact(requests)
    runs.append(SuiteRun(AUDIT_SUITE, [Outcome(AUDIT_SUITE, intact)], {}, {}))
    return runs
