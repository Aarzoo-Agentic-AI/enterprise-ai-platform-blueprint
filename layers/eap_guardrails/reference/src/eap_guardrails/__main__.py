"""`python -m eap_guardrails fetch NAME`: download a pinned classifier model and check it."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from eap_guardrails.classifier import DIRECTORY, PINNED, fetch


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eap_guardrails")
    commands = parser.add_subparsers(dest="command", required=True)
    get = commands.add_parser("fetch", help="download a pinned model and check its hashes")
    get.add_argument("name", choices=sorted(PINNED))
    get.add_argument("--directory", type=Path, default=DIRECTORY, help="default: .eap/models")
    args = parser.parse_args(argv)
    pinned = PINNED[args.name]
    print(f"{args.name}: {pinned.repository} at {pinned.revision[:12]}, {pinned.license}")
    try:
        fetch(args.name, args.directory)
    except (OSError, ValueError) as error:
        # Only the kind of error: a network message can carry a proxy's address or headers.
        print(f"{args.name}: not fetched ({type(error).__name__}: {_safe(error)})")
        return 1
    print(f"{args.name}: {len(pinned.files)} files present, every SHA-256 as pinned")
    return 0


def _safe(error: Exception) -> str:
    return str(error) if isinstance(error, ValueError) else "see the network settings"


if __name__ == "__main__":
    sys.exit(main())
