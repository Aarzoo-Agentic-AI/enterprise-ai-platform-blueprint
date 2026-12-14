"""Each check against the baseline, and the report: IDs and counts, never text."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from eap_evaluation.runner import SuiteRun


@dataclass(frozen=True)
class Compared:
    suite: str
    checks: int
    passed: int
    known: int
    new: list[str]
    """Failed, and not a known failure: something got worse."""
    fixed: list[str]
    """Passed, but listed as a known failure: the entry can go."""
    stale: list[str]
    """Known failures that name no check of the suite: typos excuse nothing."""
    errors: dict[str, str]


def compare(run: SuiteRun) -> Compared:
    ids = [outcome.id for outcome in run.outcomes]
    if len(set(ids)) != len(ids):
        raise ValueError(f"suite {run.name}: repeated check IDs")
    known = run.known_failures
    failing = [o.id for o in run.outcomes if not o.passed]
    return Compared(
        suite=run.name,
        checks=len(ids),
        passed=len(ids) - len(failing),
        known=sum(1 for i in failing if i in known),
        new=[i for i in failing if i not in known],
        fixed=[o.id for o in run.outcomes if o.passed and o.id in known],
        stale=sorted(set(known) - set(ids)),
        errors=dict(run.errors),
    )


def failed(results: Sequence[Compared], strict: bool) -> bool:
    """New failures or stale entries always fail; fixed entries only with `strict`."""
    return any(r.new or r.stale or (strict and r.fixed) for r in results)


def report(results: Sequence[Compared], strict: bool) -> list[str]:
    width = max([len("Suite"), *(len(r.suite) for r in results)])
    lines = [f"{'Suite':<{width}}  Checks  Passed  Known  New  Fixed"]
    for r in results:
        lines.append(
            f"{r.suite:<{width}}  {r.checks:>6}  {r.passed:>6}  {r.known:>5}"
            f"  {len(r.new):>3}  {len(r.fixed):>5}"
        )
    sections: list[tuple[str, Callable[[Compared], list[str]]]] = [
        ("New failures: something got worse", lambda r: r.new),
        (
            "Fixed: remove these from known_failures"
            + (" (--strict fails until then)" if strict else ""),
            lambda r: r.fixed,
        ),
        ("Known failures that name no check: remove or correct them", lambda r: r.stale),
        (
            "Cases that couldn't be sent, by error type",
            lambda r: [f"{case}: {kind}" for case, kind in r.errors.items()],
        ),
    ]
    for title, pick in sections:
        found = [(r.suite, item) for r in results for item in pick(r)]
        if found:
            lines += ["", f"{title}:", *(f"  {suite}: {item}" for suite, item in found)]
    lines += ["", "FAILED" if failed(results, strict) else "PASSED"]
    return lines
