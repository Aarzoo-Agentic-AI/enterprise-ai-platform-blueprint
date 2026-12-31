"""Shared interfaces for the Enterprise AI Platform Blueprint.

Every layer depends on this package and on no other layer. Versioned with semver;
breaking changes need an ADR (see adr/0002).
"""

from eap_contracts.context import (
    Context,
    Finding,
    FinishReason,
    LayerResult,
    Message,
    Principal,
    Role,
    Usage,
)
from eap_contracts.decision import Action, Decision, strongest
from eap_contracts.layer import Layer, StreamingLayer, supports_streaming
from eap_contracts.model import (
    Completion,
    ModelCall,
    Provider,
    ProviderError,
    ProviderErrorKind,
    StreamChunk,
    StreamingCall,
    StreamingProvider,
)
from eap_contracts.stages import (
    APPROVAL_REFUSED,
    APPROVAL_TIMEOUT,
    ARGUMENTS_INVALID,
    AUDIT_UNAVAILABLE,
    BUDGET_EXCEEDED,
    LAYER_ERROR,
    LAYER_TIMEOUT,
    SERVER_CHANGED,
    TOOL_LIMIT,
    TOOL_NOT_ALLOWED,
    TOOL_REFUSALS,
    FailMode,
    Outcome,
    Stage,
)
from eap_contracts.tools import ToolCall, ToolResult, ToolSpec
from eap_contracts.vault import PLACEHOLDER, Scope, VaultReader

__version__ = "0.2.0"

__all__ = [
    "APPROVAL_REFUSED",
    "APPROVAL_TIMEOUT",
    "ARGUMENTS_INVALID",
    "AUDIT_UNAVAILABLE",
    "BUDGET_EXCEEDED",
    "LAYER_ERROR",
    "LAYER_TIMEOUT",
    "PLACEHOLDER",
    "SERVER_CHANGED",
    "TOOL_LIMIT",
    "TOOL_NOT_ALLOWED",
    "TOOL_REFUSALS",
    "Action",
    "Completion",
    "Context",
    "Decision",
    "FailMode",
    "Finding",
    "FinishReason",
    "Layer",
    "LayerResult",
    "Message",
    "ModelCall",
    "Outcome",
    "Principal",
    "Provider",
    "ProviderError",
    "ProviderErrorKind",
    "Role",
    "Scope",
    "Stage",
    "StreamChunk",
    "StreamingCall",
    "StreamingLayer",
    "StreamingProvider",
    "ToolCall",
    "ToolResult",
    "ToolSpec",
    "VaultReader",
    "Usage",
    "strongest",
    "supports_streaming",
]
