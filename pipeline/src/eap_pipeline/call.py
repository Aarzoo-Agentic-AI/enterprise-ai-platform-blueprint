"""The simplest model call: one provider, no routing or fallback."""

from __future__ import annotations

from eap_contracts import Completion, Context, Provider


class DirectCall:
    """Stands in for the AI Gateway layer until it exists."""

    def __init__(self, provider: Provider, name: str = "gateway") -> None:
        self.name: str = name
        self._provider = provider

    async def call(self, context: Context) -> Completion:
        return await self._provider.complete(context.messages)
