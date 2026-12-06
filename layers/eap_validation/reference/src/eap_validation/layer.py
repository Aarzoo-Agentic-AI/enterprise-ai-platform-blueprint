"""Validation layer.

Implements the shared `Layer` interface from `eap_contracts` (see adr/0002).
"""

from __future__ import annotations

from eap_contracts import Context, Decision, FailMode, Stage


class ValidationLayer:
    """Checks a request's shape and size before anything else reads it.

    A second layer, `validation.output`, will check replies in `post`.
    """

    name: str = "validation"
    stage: Stage = "pre"
    # Closed: an unchecked request may be too large or malformed for the layers after it.
    fail_mode: FailMode = "closed"
    timeout_ms: int = 50

    async def process(self, context: Context) -> tuple[Context, Decision]:
        """Inspect or change the context and return it with a decision."""
        raise NotImplementedError("TODO(extension): implement Validation")
