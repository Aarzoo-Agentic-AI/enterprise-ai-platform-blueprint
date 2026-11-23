"""What a layer decides about a request, and how several decisions combine."""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Action(StrEnum):
    """A layer's verdict. Ordered by precedence: block > transform > flag > allow."""

    ALLOW = "allow"
    """Nothing to do; the request continues unchanged."""

    FLAG = "flag"
    """Something worth recording; the request continues unchanged."""

    TRANSFORM = "transform"
    """The layer changed the context (for example, tokenized personal data)."""

    BLOCK = "block"
    """Stop the request; the client gets the configured policy message."""

    @property
    def precedence(self) -> int:
        return _PRECEDENCE[self]


_PRECEDENCE = {Action.ALLOW: 0, Action.FLAG: 1, Action.TRANSFORM: 2, Action.BLOCK: 3}


class Decision(BaseModel):
    """A layer's verdict, with machine-readable reasons such as `"pii_tokenized"`.

    Reasons are short codes, never raw content: they end up in the audit log.
    `latency_ms` is measured and filled in by the pipeline, not by the layer.
    """

    model_config = ConfigDict(frozen=True)

    action: Action
    reasons: tuple[str, ...] = ()
    latency_ms: float = 0.0

    @classmethod
    def allow(cls, *reasons: str) -> Decision:
        return cls(action=Action.ALLOW, reasons=reasons)

    @classmethod
    def flag(cls, reason: str, *more: str) -> Decision:
        return cls(action=Action.FLAG, reasons=(reason, *more))

    @classmethod
    def transform(cls, reason: str, *more: str) -> Decision:
        return cls(action=Action.TRANSFORM, reasons=(reason, *more))

    @classmethod
    def block(cls, reason: str, *more: str) -> Decision:
        return cls(action=Action.BLOCK, reasons=(reason, *more))

    @property
    def blocks(self) -> bool:
        return self.action is Action.BLOCK


def strongest(actions: Iterable[Action]) -> Action:
    """The overall verdict for a request: the action with the highest precedence."""
    return max(actions, key=lambda action: action.precedence, default=Action.ALLOW)
