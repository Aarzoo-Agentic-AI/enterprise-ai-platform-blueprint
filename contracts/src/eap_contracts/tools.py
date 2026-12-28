"""Tool calls: what a model may call, what it asked for, and what came back. See adr/0005."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

TOOL_NAME = r"^[A-Za-z0-9_-]{1,64}(\.[A-Za-z0-9_-]{1,64})?$"
"""A tool's name: `tool`, or `server.tool` for a tool on an MCP server."""

CALL_ID = r"^[A-Za-z0-9_-]{1,64}$"


class ToolSpec(BaseModel):
    """A tool the model is told about: its name, what it does, and its arguments' schema.

    The agent puts the tools the Tool Gateway allows for this tenant and role in
    `Context.tools`; the model is told about no others. Descriptions are reviewed like code:
    the model reads them as instructions.
    """

    model_config = ConfigDict(frozen=True)

    name: str = Field(pattern=TOOL_NAME)
    description: str = ""
    input_schema: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )
    """A JSON Schema for the arguments, which are always an object."""

    @field_validator("input_schema")
    @classmethod
    def _object(cls, schema: dict[str, Any]) -> dict[str, Any]:
        if schema.get("type") != "object":
            raise ValueError("input_schema must describe an object")
        return schema


class ToolCall(BaseModel):
    """A call the model asked for. Its arguments are untrusted, like any model output, and
    hold placeholders, not personal data: only the Tool Gateway restores values, into the
    arguments a tool lists."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(pattern=CALL_ID)
    name: str = Field(pattern=TOOL_NAME)
    arguments: dict[str, Any] = Field(default_factory=dict)

    @field_validator("arguments")
    @classmethod
    def _json(cls, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            json.dumps(arguments, allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError("arguments must be a JSON object") from None
        return arguments

    def texts(self) -> list[str]:
        """Every string in the arguments, at any depth: what text checks read."""
        found: list[str] = []
        pending: list[Any] = [self.arguments]
        while pending:
            value = pending.pop()
            if isinstance(value, str):
                found.append(value)
            elif isinstance(value, dict):
                pending.extend(reversed(list(value.values())))
            elif isinstance(value, list):
                pending.extend(reversed(value))
        return found


class ToolResult(BaseModel):
    """What a tool call returned, or the reason it was refused. The agent sends it to the model
    in the next request, as a `tool` message with the call's ID."""

    model_config = ConfigDict(frozen=True)

    tool_call_id: str = Field(pattern=CALL_ID)
    content: str = ""
    refused: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    """A shared reason code, such as `tool_not_allowed`. Never the arguments or the tool's
    own error text, which can repeat them."""
