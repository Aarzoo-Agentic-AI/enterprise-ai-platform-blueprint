"""Agent / Tool Gateway: every tool call an agent makes goes through one place, which runs it
or refuses it by a code. Tools in this process and from pinned MCP servers, approval, and
placeholders in arguments. Connecting to MCP servers needs the `mcp` extra."""

from eap_tool_gateway.approval import Answer, Approver, PendingCall
from eap_tool_gateway.audit import ApprovalState, AuditWriter, tool_record
from eap_tool_gateway.checks import ArgumentChecks, SchemaRefused, closed_schema
from eap_tool_gateway.config import (
    Approval,
    ArgumentRule,
    Limits,
    PersonalData,
    RiskClass,
    ServerConfig,
    ToolConfig,
    ToolGatewayConfig,
    load_config,
)
from eap_tool_gateway.dataguard import Restored, restore
from eap_tool_gateway.gateway import (
    CHECK_FAILED,
    TOOL_ERROR,
    TOOL_TIMEOUT,
    AllowlistToolGateway,
    ServerChanged,
    ServerLink,
    Tool,
    ToolFunction,
    ToolGateway,
    load_tool_gateway,
)
from eap_tool_gateway.servers import (
    Launch,
    McpServer,
    McpServers,
    ToolReportedError,
    UnsupportedContent,
    canonical_tools,
    launch,
    list_tools,
    tools_digest,
)

__all__ = [
    "CHECK_FAILED",
    "TOOL_ERROR",
    "TOOL_TIMEOUT",
    "AllowlistToolGateway",
    "Answer",
    "Approval",
    "ApprovalState",
    "Approver",
    "ArgumentChecks",
    "ArgumentRule",
    "AuditWriter",
    "Launch",
    "Limits",
    "McpServer",
    "McpServers",
    "PendingCall",
    "PersonalData",
    "Restored",
    "RiskClass",
    "SchemaRefused",
    "ServerChanged",
    "ServerConfig",
    "ServerLink",
    "Tool",
    "ToolConfig",
    "ToolFunction",
    "ToolGateway",
    "ToolGatewayConfig",
    "ToolReportedError",
    "UnsupportedContent",
    "canonical_tools",
    "closed_schema",
    "launch",
    "list_tools",
    "load_config",
    "load_tool_gateway",
    "restore",
    "tool_record",
    "tools_digest",
]
