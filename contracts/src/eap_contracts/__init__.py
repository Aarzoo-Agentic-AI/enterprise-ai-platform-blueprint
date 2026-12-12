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
    AUDIT_UNAVAILABLE,
    BUDGET_EXCEEDED,
    LAYER_ERROR,
    LAYER_TIMEOUT,
    FailMode,
    Outcome,
    Stage,
)

__version__ = "0.1.0"

__all__ = [
    "AUDIT_UNAVAILABLE",
    "BUDGET_EXCEEDED",
    "LAYER_ERROR",
    "LAYER_TIMEOUT",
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
    "Stage",
    "StreamChunk",
    "StreamingCall",
    "StreamingLayer",
    "StreamingProvider",
    "Usage",
    "strongest",
    "supports_streaming",
]
