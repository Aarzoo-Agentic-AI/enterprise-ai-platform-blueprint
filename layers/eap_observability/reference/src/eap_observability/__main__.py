"""`python -m eap_observability verify <chains folder> --checkpoints <folder>`.

Prints one line per chain and exits with 0 if every chain is intact, 1 if not. It names files,
never full paths, and never prints record contents.
"""

from __future__ import annotations

import argparse
import sys

from eap_observability.checkpoints import HmacSigner, LocalCheckpoints
from eap_observability.verify import ChainReport, verify


def describe(report: ChainReport) -> list[str]:
    if not report.intact:
        return [f"{report.chain}: BROKEN at {report.problems[0].explain()}"] + [
            f"  also {problem.explain()}" for problem in report.problems[1:]
        ]
    lines = [
        f"{report.chain}: intact, {_count(report.records, 'record')},"
        f" {_count(report.checkpoints, 'checkpoint')},"
        f" {report.unprotected} after the last checkpoint"
    ]
    if report.incomplete_last_line:
        lines.append("  the last line was cut off mid-write, by a crash for example; not counted")
    return lines


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eap_observability")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("verify", help="check the audit chains against their checkpoints")
    check.add_argument("chains", help="the folder that holds one folder per chain")
    check.add_argument("--checkpoints", required=True, help="the folder of signed checkpoints")
    check.add_argument(
        "--key-env", default="EAP_AUDIT_KEY", help="the environment variable with the key"
    )
    args = parser.parse_args(argv)
    try:
        signer = HmacSigner.from_env(args.key_env)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    reports = verify(args.chains, LocalCheckpoints(args.checkpoints), signer)
    if not reports:
        print("no chains found")
    for report in reports:
        print("\n".join(describe(report)))
    return 0 if all(report.intact for report in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
