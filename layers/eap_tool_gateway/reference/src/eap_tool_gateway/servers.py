"""MCP servers: the gateway as a client to the servers its config lists, each pinned.

Install the `mcp` extra to connect:

    uv sync --all-packages --extra mcp

Without it, this module still imports: the pin's hash and the command a server is started
with need nothing from the SDK, and connecting fails with the command above.

A server's tool list is pinned by its SHA-256 in the config. It is hashed again when the
gateway connects, and whenever the server says its tools changed. A list that differs stops
the gateway from starting, or, once it runs, refuses that server's tools with `server_changed`
until the gateway restarts with a reviewed pin. Sampling, elicitation, and roots are never
offered to a server, so it can't ask the model or the user anything through the gateway.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Mapping, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from functools import partial
from types import TracebackType
from typing import TYPE_CHECKING, Any

from eap_contracts import ToolSpec
from eap_tool_gateway.config import ServerConfig, ToolGatewayConfig
from eap_tool_gateway.gateway import ServerChanged, Tool

if TYPE_CHECKING:
    from anyio.abc import TaskGroup
    from mcp import Client
    from mcp.client.subscriptions import Subscription

logger = logging.getLogger(__name__)

INSTALL = "uv sync --all-packages --extra mcp"
PINNED = ("name", "title", "description", "inputSchema", "outputSchema", "annotations")
"""The parts of each tool the pin covers: what the model is told, the schemas, and the hints."""
MAX_PAGES = 100
CALL_TIMEOUT_S = 600.0
"""The longest a tool call may wait for the server; each tool's own `timeout_ms` is shorter."""
CONTAINER_RUNTIME = "docker"


class ToolReportedError(Exception):
    """The server answered the call with an error. Its text isn't kept: it can hold data."""


class UnsupportedContent(Exception):
    """The server answered with something other than text, such as an image."""


def canonical_tools(tools: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The pinned parts of a tool list, as the server lists them (MCP's field names), by name."""
    listed = [{key: tool[key] for key in PINNED if tool.get(key) is not None} for tool in tools]
    return sorted(listed, key=lambda tool: json.dumps(tool.get("name"), sort_keys=True))


def tools_digest(tools: Sequence[Mapping[str, Any]]) -> str:
    """The SHA-256 of the canonical tool list, as `tools_sha256` holds it."""
    text = json.dumps(
        canonical_tools(tools), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Launch:
    """How a server is started: the program, its arguments, and the variables it gets."""

    command: str
    args: tuple[str, ...]
    env: Mapping[str, str]
    """The variables the config names, with their values; never logged."""


def launch(
    server: ServerConfig,
    environ: Mapping[str, str] | None = None,
    runtime: str = CONTAINER_RUNTIME,
) -> Launch:
    """The command for a server, with the variables its config names and no others.

    The MCP SDK also passes a few variables a program needs to start, such as `PATH` and the
    home folder. In a container, the server sees only the variables named here.
    """
    environ = os.environ if environ is None else environ
    missing = [name for name in server.env if name not in environ]
    if missing:
        raise ValueError(f"variables the server needs aren't set: {', '.join(missing)}")
    env = {name: environ[name] for name in server.env}
    if server.runs_in == "process":
        return Launch(server.command[0], tuple(server.command[1:]), env)
    assert server.image is not None  # the config checks it
    memory = f"{server.memory_mb}m"
    flags = [
        "run",
        "--rm",
        "--interactive",  # MCP over stdin and stdout
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=16m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65534:65534",
        "--memory",
        memory,
        "--memory-swap",
        memory,
        "--pids-limit",
        str(server.pids),
    ]
    for name in server.env:
        # By name only: the runtime reads the value from its own environment, so a value is
        # never on a command line, where other users of the host can see it.
        flags += ["--env", name]
    return Launch(runtime, (*flags, server.image, *server.command), env)


class McpServer:
    """One connected server, and whether its tool list is still the one pinned."""

    def __init__(self, name: str, config: ServerConfig) -> None:
        self._name = name
        self._config = config
        self._client: Client | None = None
        self._group: TaskGroup | None = None
        self._listed: dict[str, dict[str, Any]] = {}
        self._current = False

    @property
    def name(self) -> str:
        return self._name

    def current(self) -> bool:
        return self._current

    async def connect(self, stack: AsyncExitStack, target: Any = None) -> None:
        """Start the server, or connect to `target` in its place, and check its pin.

        Raises `ServerChanged` if the tool list isn't the one pinned: nothing that wasn't
        reviewed is registered.
        """
        import anyio
        from mcp import Client, StdioServerParameters
        from mcp.client.subscriptions import ListenNotSupportedError

        if target is None:
            started = launch(self._config)
            target = StdioServerParameters(
                command=started.command, args=list(started.args), env=dict(started.env)
            )
        # No sampling, elicitation, or roots callbacks, so none of them is offered. No cache,
        # so every listing reaches the server.
        client = Client(
            target,
            cache=None,
            message_handler=self._on_message,
            read_timeout_seconds=self._config.connect_timeout_s,
        )
        self._client = await stack.enter_async_context(client)
        try:
            listen = await stack.enter_async_context(client.listen(tools_list_changed=True))
        except ListenNotSupportedError:
            listen = None  # an older server: its notices come to `_on_message`
        self._group = await stack.enter_async_context(anyio.create_task_group())
        stack.callback(self._group.cancel_scope.cancel)  # runs first when the stack closes
        if listen is not None:
            self._group.start_soon(self._watch, listen)
        # Listed after the watch starts, so a change can't fall between the two.
        tools = await _list(client)
        digest = tools_digest(tools)
        if digest != self._config.tools_sha256:
            raise ServerChanged(f"the tool list of {self._name} isn't the one pinned")
        self._listed = {str(tool.get("name")): tool for tool in tools}
        self._current = True

    async def check(self) -> None:
        """List the tools again. A list that differs, or can't be listed, stops the server's
        tools for as long as the gateway runs."""
        if not self._current or self._client is None:
            return
        try:
            same = tools_digest(await _list(self._client)) == self._config.tools_sha256
        except Exception as error:
            kind = type(error).__name__
            logger.warning("mcp server %s couldn't be checked (%s)", self._name, kind)
            same = False
        if not same and self._current:
            self._current = False
            logger.warning("mcp server %s changed its tools: server_changed", self._name)

    def tool(self, name: str) -> Tool:
        """The tool `name` of this server, as `server.name`, with its listed schema."""
        listed = self._listed.get(name)
        if listed is None:
            raise ValueError(f"the server doesn't offer a configured tool: {self._name}.{name}")
        spec = ToolSpec(
            name=f"{self._name}.{name}",
            description=str(listed.get("description") or ""),
            input_schema=listed.get("inputSchema") or {"type": "object", "properties": {}},
        )
        return Tool(spec, partial(self.call, name), self)

    async def call(self, name: str, arguments: dict[str, Any]) -> str:
        from mcp.types import TextContent

        if not self._current or self._client is None:
            raise ServerChanged(self._name)
        result = await self._client.call_tool(name, arguments, read_timeout_seconds=CALL_TIMEOUT_S)
        if not self._current:  # changed while the call ran: its result isn't passed on
            raise ServerChanged(self._name)
        if result.is_error:
            raise ToolReportedError()
        texts = []
        for block in result.content:
            if not isinstance(block, TextContent):
                raise UnsupportedContent(type(block).__name__)
            texts.append(block.text)
        if not texts and result.structured_content is not None:
            return json.dumps(result.structured_content, ensure_ascii=False)
        return "\n".join(texts)

    async def _watch(self, listen: Subscription) -> None:
        try:
            async for _event in listen:
                await self.check()
        except Exception as error:
            kind = type(error).__name__
            logger.warning("mcp server %s: change stream lost (%s)", self._name, kind)
        # Changes can't be heard any more, so the tools stop until the gateway restarts.
        if self._current:
            self._current = False
            logger.warning("mcp server %s: no longer watched, so its tools stop", self._name)

    async def _on_message(self, message: Any) -> None:
        from mcp.types import ToolListChangedNotification

        if isinstance(message, ToolListChangedNotification) and self._group is not None:
            self._group.start_soon(self.check)


class McpServers:
    """Every server in the config, connected and checked, as an async context manager::

        async with McpServers(config) as servers:
            gateway = load_tool_gateway(config, [*tools, *servers.tools()], audit)

    The servers stop when the block ends. `targets` gives an in-memory server in place of a
    server's command, for tests.
    """

    def __init__(
        self,
        config: ToolGatewayConfig,
        *,
        targets: Mapping[str, Any] | None = None,
    ) -> None:
        self._config = config
        self._targets = dict(targets or {})
        unknown = sorted(set(self._targets) - set(config.servers))
        if unknown:
            raise ValueError(f"targets for servers not in the config: {', '.join(unknown)}")
        self._servers: dict[str, McpServer] = {}
        self._stack: AsyncExitStack | None = None

    async def __aenter__(self) -> McpServers:
        try:
            import mcp  # noqa: F401
        except ImportError:
            raise RuntimeError(f"MCP servers need the mcp extra: {INSTALL}") from None
        stack = AsyncExitStack()
        await stack.__aenter__()
        try:
            for name, server in self._config.servers.items():
                link = McpServer(name, server)
                await link.connect(stack, self._targets.get(name))
                self._servers[name] = link
        except BaseException:
            # Closed as if nothing failed, so the error comes out as itself, not wrapped by the
            # servers' task groups.
            await stack.aclose()
            raise
        self._stack = stack
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        stack, self._stack = self._stack, None
        if stack is not None:
            await stack.__aexit__(kind, error, trace)

    def __getitem__(self, name: str) -> McpServer:
        return self._servers[name]

    def tools(self) -> list[Tool]:
        """The configured tools of every server; a server's other tools aren't registered."""
        return [
            self._servers[server].tool(tool)
            for server, _, tool in (name.partition(".") for name in self._config.tools)
            if server in self._servers
        ]


async def list_tools(
    server: ServerConfig, target: Any = None, *, environ: Mapping[str, str] | None = None
) -> list[dict[str, Any]]:
    """A server's tool list, unchecked, for review and for its pin."""
    from mcp import Client, StdioServerParameters

    if target is None:
        started = launch(server, environ)
        target = StdioServerParameters(
            command=started.command, args=list(started.args), env=dict(started.env)
        )
    async with Client(target, cache=None, read_timeout_seconds=server.connect_timeout_s) as client:
        return await _list(client)


async def _list(client: Client) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        page = await client.list_tools(cursor=cursor)
        tools += [
            tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in page.tools
        ]
        cursor = page.next_cursor
        if cursor is None:
            return tools
    raise ValueError("the tool list has too many pages")
