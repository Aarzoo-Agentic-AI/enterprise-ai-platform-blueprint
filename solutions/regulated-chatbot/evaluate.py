"""The chatbot's release gate: `uv run tasks.py eval [SUITE ...] [--strict]`.

Replays the suites in configs/evaluation.yaml through the chatbot's whole pipeline, with a
test model, and compares every check with the known failures listed there. Exits with 1 on a
new failure, a known failure that names no check, or, with --strict, a fixed one. The report
shows IDs and counts only, never a case's text. See layers/eap_evaluation/design.md.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

from eap_evaluation import compare, failed, load_config, report, run, suites
from eap_regulated_chatbot.chatbot import CONFIGS, SOLUTION
from eap_regulated_chatbot.evaluation import ChatbotTarget

ROOT = SOLUTION.parents[1]  # the repository: suite files are named relative to it


def main(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="uv run tasks.py eval", description=__doc__)
    parser.add_argument("suites", nargs="*", help="run only these suites")
    parser.add_argument(
        "--strict", action="store_true", help="also fail on known failures that now pass (CI)"
    )
    chosen = parser.parse_args(args)
    try:
        config = load_config(CONFIGS / "evaluation.yaml")
        selected = suites(config, ROOT, chosen.suites)
    except ValueError as error:
        print(f"Can't start: {error}")
        return 1
    with tempfile.TemporaryDirectory(prefix="eap-eval-", ignore_cleanup_errors=True) as folder:
        runs = asyncio.run(run(selected, ChatbotTarget(Path(folder))))
    results = [compare(one) for one in runs]
    print("\n".join(report(results, chosen.strict)))
    return 1 if failed(results, chosen.strict) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
