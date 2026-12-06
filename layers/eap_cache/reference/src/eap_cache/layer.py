"""Semantic Cache: an interface stub.

Not a pipeline layer. A cache hit must skip the model, which a layer can't do, so the cache
wraps the pipeline's `call` step (`eap_contracts.ModelCall`), such as the AI Gateway. It runs
after every `pre` layer, so it only sees sanitized text, and every `post` layer still checks
a cached reply.
"""

from __future__ import annotations

from eap_contracts import Completion, Context, ModelCall


class CacheCall:
    """Answers from the cache when the same tenant asked something similar before.

    Otherwise it calls `inner` and keeps the reply. Entries are never shared between tenants.
    """

    def __init__(self, inner: ModelCall, min_similarity: float = 0.95) -> None:
        self.name = "cache"
        self.inner = inner
        self.min_similarity = min_similarity

    async def call(self, context: Context) -> Completion:
        raise NotImplementedError("TODO(extension): implement Semantic Cache")
