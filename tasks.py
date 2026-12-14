"""Project tasks, the same on every OS: `uv run tasks.py <task>`. Without one, it lists them."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

TASKS: dict[str, list[list[str]]] = {
    "demo": [["python", "solutions/regulated-chatbot/demo.py"]],
    "serve": [["python", "solutions/regulated-chatbot/serve.py"]],
    "ask": [["python", "solutions/regulated-chatbot/ask.py"]],
    "test": [["pytest"]],
    "bench": [["python", "benchmarks/run.py"]],
    # The release gate: the chatbot's suites against their known failures (CI adds --strict).
    "eval": [["python", "solutions/regulated-chatbot/evaluate.py"]],
    # Sends prompts to the hosted providers that have a key: never part of the tests or CI.
    "live": [["python", "providers/hosted/examples/live.py"]],
    "lint": [["ruff", "check", "."], ["ruff", "format", "--check", "."], ["mypy", "."]],
    "links": [["python", "scripts/check_links.py"]],
}


def main(args: list[str]) -> int:
    if not args or args[0] not in TASKS:
        print(f"Usage: uv run tasks.py [{' | '.join(TASKS)}]")
        return 2
    task, *extra = args
    if extra and len(TASKS[task]) > 1:
        print(f"{task} takes no extra arguments")
        return 2
    # --all-packages installs every workspace member, so this works on a fresh clone.
    uv = [os.environ.get("UV", "uv"), "run", "--all-packages"]
    codes = [
        subprocess.run([*uv, *command, *extra], cwd=ROOT).returncode for command in TASKS[task]
    ]
    return next((code for code in codes if code), 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
