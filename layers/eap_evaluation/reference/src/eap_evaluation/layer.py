"""Evaluation layer.

Implements the shared `Layer` interface from `eap_contracts` (see adr/0002).
"""

from __future__ import annotations

from eap_contracts import Context, Decision, FailMode, Stage


class EvaluationLayer:
    """Picks a sample of live requests for quality checks that run later. Designed, not built:
    see design.md#online-sampling.

    Checks never run inside the request: a judge model would add seconds. Test suites before a
    release run outside the pipeline, with `run` (runner.py).
    """

    name: str = "evaluation"
    stage: Stage = "finally"
    # Open: a missed sample must never cost a user their reply.
    fail_mode: FailMode = "open"
    timeout_ms: int = 50

    async def process(self, context: Context) -> tuple[Context, Decision]:
        """Inspect or change the context and return it with a decision."""
        raise NotImplementedError("online sampling is designed, not built: see design.md")
