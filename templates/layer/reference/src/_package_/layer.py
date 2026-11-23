"""${title} layer.

Interface stub. Once the shared contracts exist (Day 3, `eap_contracts`), this class
implements the `Layer` interface and uses its `Context` and `Decision` types.
"""

from __future__ import annotations

from typing import Any, Literal


class ${class_name}Layer:
    """${summary}"""

    name: str = "${name}"
    stage: Literal["pre", "post", "both", "finally"] = "pre"
    fail_mode: Literal["open", "closed"] = "closed"
    timeout_ms: int = 200

    async def process(self, context: Any) -> tuple[Any, Any]:
        """Inspect or change the context and return it with a decision."""
        raise NotImplementedError("TODO(extension): implement ${title}")
