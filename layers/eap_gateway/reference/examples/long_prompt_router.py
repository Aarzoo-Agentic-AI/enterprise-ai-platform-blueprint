"""Worked example: long prompts go to a target with a larger context. See extension-points.md."""

from __future__ import annotations

from collections.abc import Sequence

from eap_contracts import Context


class LongPromptRouter:
    """Puts the target with the larger context first when the prompt is long."""

    def __init__(self, large: str, over_chars: int) -> None:
        self.large = large
        self.over_chars = over_chars

    async def order(self, context: Context, targets: Sequence[str]) -> Sequence[str]:
        length = sum(len(message.content) for message in context.messages)
        if length <= self.over_chars or self.large not in targets:
            return targets
        return [self.large, *(name for name in targets if name != self.large)]
