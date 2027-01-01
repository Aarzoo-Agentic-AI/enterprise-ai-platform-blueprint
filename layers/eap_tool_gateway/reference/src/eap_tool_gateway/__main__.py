"""`python -m eap_tool_gateway pin SERVER --config tool_gateway.yaml`

Starts the server as its config says, lists its tools, and prints the pinned parts of the
list for review, then its SHA-256 for `tools_sha256`. Review the descriptions before you
update the pin: the model reads them as instructions. Needs the `mcp` extra.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from eap_tool_gateway.config import load_config
from eap_tool_gateway.servers import INSTALL, canonical_tools, list_tools, tools_digest

USABLE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def main(argv: Sequence[str] | None = None, *, targets: Mapping[str, Any] | None = None) -> int:
    """`targets` gives an in-memory server in place of a server's command, for tests."""
    parser = argparse.ArgumentParser(prog="python -m eap_tool_gateway")
    commands = parser.add_subparsers(dest="command", required=True)
    pin = commands.add_parser("pin", help="print a server's tool list and its SHA-256")
    pin.add_argument("server")
    pin.add_argument("--config", required=True)
    args = parser.parse_args(argv)

    config = load_config(args.config)
    server = config.servers.get(args.server)
    if server is None:
        print(f"No server named {args.server} in the config.", file=sys.stderr)
        return 2
    try:
        import mcp  # noqa: F401
    except ImportError:
        print(f"Needs the mcp extra: {INSTALL}", file=sys.stderr)
        return 2
    tools = asyncio.run(list_tools(server, (targets or {}).get(args.server)))
    digest = tools_digest(tools)
    # Escaped, so a description can't send control characters to the terminal, or show text
    # backwards (U+202E) to the person reviewing it.
    print(json.dumps(canonical_tools(tools), indent=2, sort_keys=True, ensure_ascii=True))
    unusable = [tool for tool in tools if not USABLE.match(str(tool.get("name")))]
    if unusable:
        print(f"{len(unusable)} tool(s) can't be used here: a name must be 1 to 64 letters,")
        print("digits, _ or -, to become server.tool. They are still part of the pin.")
    print(f"tools_sha256: {digest}")
    pinned = "matches" if digest == server.tools_sha256 else "differs from"
    print(f"This {pinned} the pin in the config.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
