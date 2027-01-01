"""Runs the benchmarks.

`uv run tasks.py bench [sanitization | guardrails | gateway | finops | layers | tools] [--write]`
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCHMARKS = ["sanitization", "guardrails", "gateway", "finops", "layers", "tools"]


def main(args: list[str]) -> int:
    names = [arg for arg in args if arg != "--write"]
    write = ["--write"] if "--write" in args else []
    # Timings differ on every run, so `--write` needs a name: nothing is replaced by accident.
    if not set(names) <= set(BENCHMARKS) or (write and not names):
        print(f"Usage: uv run tasks.py bench [{' | '.join(BENCHMARKS)}] [--write]")
        print("--write needs a name")
        return 2
    codes = [
        subprocess.run([sys.executable, str(HERE / f"{name}.py"), *write]).returncode
        for name in names or BENCHMARKS
    ]
    return next((code for code in codes if code), 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
