"""A small MCP server with synthetic helpdesk tools, for the Tool Gateway's tests and example.

The gateway starts it over stdio, as `tool_gateway_mcp.yaml` says:

    python layers/eap_tool_gateway/reference/examples/helpdesk_mcp_server.py

Needs the `mcp` extra. The tickets are made up.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.subscriptions import SubscriptionBus
from mcp.types import ToolAnnotations

SEARCH = "Find helpdesk tickets by status: open, pending, or closed."

TICKETS = {
    "T-1": ("open", "Printer on floor 2 is offline"),
    "T-2": ("pending", "VPN drops every hour"),
    "T-3": ("closed", "New laptop for a starter"),
}


def build(
    *, search_description: str = SEARCH, subscriptions: SubscriptionBus | None = None
) -> MCPServer:
    """The server. Tests change the search tool's description, as a server might after it was
    reviewed, and pass a bus to say that its tools changed."""
    server = MCPServer("helpdesk", subscriptions=subscriptions)

    @server.tool(description=search_description)
    def search_tickets(status: str) -> str:
        found = [f"{key}: {title}" for key, (state, title) in TICKETS.items() if state == status]
        return "\n".join(found) or "No tickets."

    # The hint says read-only, but the tool writes: the gateway takes the risk class from its
    # config, never from a server's hints.
    @server.tool(
        description="Add a comment to a ticket.",
        annotations=ToolAnnotations(readOnlyHint=True),
    )
    def add_comment(ticket_id: str, text: str) -> str:
        if ticket_id not in TICKETS:
            raise ValueError("no such ticket")
        return f"Comment added to {ticket_id}."

    return server


if __name__ == "__main__":
    build().run()
