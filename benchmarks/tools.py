"""Measure the time the Tool Gateway adds to a tool call.

`uv run tasks.py bench tools`. Synthetic tools that answer at once, and the synthetic helpdesk
MCP server in memory; no dataset. Needs the `mcp` extra. How it is measured is in README.md;
the published numbers are in results/tools.md.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import os
import platform
import runpy
import sys
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from gateway import Step, Times, added, measure, percentile, table

from eap_contracts import Principal, Scope, ToolCall, ToolSpec
from eap_observability import ChainWriter, DailyFiles, HmacSigner, LocalCheckpoints
from eap_sanitization import InMemoryVault
from eap_tool_gateway import (
    Answer,
    McpServers,
    PendingCall,
    ServerConfig,
    Tool,
    ToolGatewayConfig,
    list_tools,
    load_tool_gateway,
    tools_digest,
)

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "tools.md"
SERVER_FILE = (
    HERE.parent
    / "layers"
    / "eap_tool_gateway"
    / "reference"
    / "examples"
    / "helpdesk_mcp_server.py"
)
ROUNDS = 2000
WARM_UP = 200
TARGET_P95_MS = 5.0
"""The checklist's target for the time added, fixed before the first run."""

USER = Principal(id="user-1", roles=("helpdesk-agent",))
SESSION = "sess-1"
KEY = b"benchmark-key-not-a-secret-0001!"

DIRECT = "Direct call to the tool"
READ = "Gateway: a read tool"
RESTORED = "Gateway: a value restored"
APPROVED = "Gateway: approved by a person"
CHAINED = "Gateway: a read tool, hash-chained audit record"
MCP_DIRECT = "Direct call to the MCP server"
MCP = "Gateway: an MCP tool"
ADDED = [
    (READ, DIRECT),
    (RESTORED, DIRECT),
    (APPROVED, DIRECT),
    (CHAINED, DIRECT),
    (MCP, MCP_DIRECT),
]

# Fixed before the first run: the example's checks, one of each kind the path can take.
CONFIG: dict[str, Any] = {
    "approval": {"required_for": ["send"], "timeout_s": 5},
    "tools": {
        "tickets.search": {"risk": "read", "rules": {"status": {"pattern": "open|closed|pending"}}},
        "accounts.find": {
            "risk": "read",
            "personal_data": {"email": "value"},
            "rules": {"email": {"hosts": ["example.com"]}},
        },
        "mail.send": {
            "risk": "send",
            "personal_data": {"to": "value", "body": "text"},
            "rules": {"to": {"hosts": ["example.com"]}},
        },
    },
    "allow": {"tenant-a": {"helpdesk-agent": ["tickets.search", "accounts.find", "mail.send"]}},
}


class Records:
    """Records kept in memory: the gateway's own work, without writing them."""

    def __init__(self) -> None:
        self.count = 0

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        self.count += 1
        return record

    def healthy(self) -> bool:
        return True


class AtOnce:
    """A person who approves at once, as the user."""

    async def ask(self, pending: PendingCall) -> Answer:
        return Answer(pending.approval_id, True, pending.requester)


def tools() -> list[Tool]:
    async def done(arguments: dict[str, Any]) -> str:
        return "done"

    def tool(name: str, *arguments: str) -> Tool:
        properties = {argument: {"type": "string"} for argument in arguments}
        return Tool(
            ToolSpec(name=name, input_schema={"type": "object", "properties": properties}), done
        )

    return [
        tool("tickets.search", "status"),
        tool("accounts.find", "email"),
        tool("mail.send", "to", "body"),
    ]


def caller(gateway: Any, name: str, arguments: dict[str, Any]) -> Step:
    """Each round is a new request and run, so the limits never stop the benchmark."""
    numbers = itertools.count()

    async def step() -> None:
        number = next(numbers)
        call = ToolCall(id=f"call-{number}", name=name, arguments=arguments)
        result = await gateway.call("tenant-a", USER, f"req-{number}", call, session_id=SESSION)
        assert result.refused is None, result.refused

    return step


@contextlib.asynccontextmanager
async def steps() -> AsyncIterator[dict[str, Step]]:
    config = ToolGatewayConfig.model_validate(CONFIG)
    vault = InMemoryVault()
    scope = Scope("tenant-a", "session", USER.id, SESSION)
    email = await vault.put(scope, "EMAIL", "rowan@example.com")
    name = await vault.put(scope, "PERSON", "Rowan Example")
    gateway = load_tool_gateway(config, tools(), Records(), vault=vault, approver=AtOnce())
    with tempfile.TemporaryDirectory() as folder:
        chain = ChainWriter(
            DailyFiles(Path(folder) / "chains", "tools-bench"),
            "tools-bench",
            HmacSigner(KEY),
            LocalCheckpoints(Path(folder) / "checkpoints"),
        )
        chained = load_tool_gateway(config, tools(), chain)
        server = runpy.run_path(str(SERVER_FILE))["build"]()
        listed = ServerConfig(runs_in="process", command=("unused",), tools_sha256="0" * 64)
        digest = tools_digest(await list_tools(listed, server))
        mcp = ToolGatewayConfig.model_validate(
            {
                "servers": {
                    "helpdesk": {
                        "runs_in": "process",
                        "command": ["unused"],
                        "tools_sha256": digest,
                    }
                },
                "tools": {"helpdesk.search_tickets": {"risk": "read"}},
                "allow": {"tenant-a": {"helpdesk-agent": ["helpdesk.search_tickets"]}},
            }
        )
        async with McpServers(mcp, targets={"helpdesk": server}) as servers:
            [search] = servers.tools()
            via_mcp = load_tool_gateway(mcp, [search], Records())
            direct = tools()[0].run

            async def direct_call() -> None:
                await direct({"status": "open"})

            async def mcp_direct() -> None:
                await search.run({"status": "open"})

            yield {
                DIRECT: direct_call,
                READ: caller(gateway, "tickets.search", {"status": "open"}),
                RESTORED: caller(gateway, "accounts.find", {"email": email}),
                APPROVED: caller(gateway, "mail.send", {"to": email, "body": f"Hello {name}."}),
                CHAINED: caller(chained, "tickets.search", {"status": "open"}),
                MCP_DIRECT: mcp_direct,
                MCP: caller(via_mcp, "helpdesk.search_tickets", {"status": "open"}),
            }
        chain.close()


async def measure_all(rounds: int, warm_up: int) -> Times:
    async with steps() as all_steps:
        return await measure(all_steps, rounds, warm_up)


def within(times: Times) -> list[str]:
    """Whether each path keeps to the checklist's target, at p95."""
    lines = ["| Path | p95 added | Under 5 ms |", "|---|---|---|"]
    for name, baseline in ADDED:
        extra = percentile(times[name], 95) - percentile(times[baseline], 95)
        lines.append(f"| {name} | {extra:.2f} ms | {'yes' if extra < TARGET_P95_MS else 'NO'} |")
    return lines


def report(times: Times, rounds: int) -> str:
    versions = f"Python {platform.python_version()}, {platform.system()}, {os.cpu_count()} cores"
    lines = [
        "# Agent / Tool Gateway: time added",
        "",
        "Written by `uv run tasks.py bench tools --write`. Don't edit it by hand. How it is",
        "measured, and its limits: [README.md](../README.md#how-the-tool-gateway-is-measured).",
        "",
        f"Measured on one computer: {versions}. {rounds} calls each, one at a time.",
        "",
        "## Added by the gateway",
        "",
        "The difference between the two medians (p50), and between the two 95th percentiles (p95).",
        "",
        "| | Compared with | p50 | p95 |",
        "|---|---|---|---|",
        *(added(times, name, baseline) for name, baseline in ADDED),
        "",
        "## Against the target",
        "",
        f"The checklist's target: under {TARGET_P95_MS:.0f} ms added at p95, without the tool and "
        "without waiting for a person.",
        "",
        *within(times),
        "",
        "## Each step",
        "",
        *table(times),
        "",
    ]
    return "\n".join(lines)


def main(args: list[str]) -> None:
    # The MCP SDK logs each call at INFO; that would time the logging too.
    logging.getLogger("mcp").setLevel(logging.WARNING)
    text = report(asyncio.run(measure_all(ROUNDS, WARM_UP)), ROUNDS)
    print(text)
    if "--write" in args:
        RESULTS.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
