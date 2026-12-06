"""Prompt Registry layer.

Implements the shared `Layer` interface from `eap_contracts` (see adr/0002).
"""

from __future__ import annotations

from eap_contracts import Context, Decision, FailMode, Stage


class PromptsLayer:
    """Puts the approved version of a named prompt template into the request."""

    name: str = "prompts"
    stage: Stage = "pre"
    # Closed: without the approved prompt, the model would get an unreviewed one.
    fail_mode: FailMode = "closed"
    timeout_ms: int = 50

    async def process(self, context: Context) -> tuple[Context, Decision]:
        """Inspect or change the context and return it with a decision."""
        raise NotImplementedError("TODO(extension): implement Prompt Registry")
