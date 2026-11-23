import pytest
from pydantic import ValidationError

from eap_contracts import (
    Action,
    Context,
    Decision,
    FailMode,
    Layer,
    LayerResult,
    Message,
    Stage,
    StreamingLayer,
    strongest,
    supports_streaming,
)


def make_context() -> Context:
    return Context(
        request_id="req-1",
        tenant_id="acme",
        messages=[Message(role="user", content="Hello")],
    )


class AllowLayer:
    name: str = "allow"
    stage: Stage = "pre"
    fail_mode: FailMode = "closed"
    timeout_ms: int = 100

    async def process(self, context: Context) -> tuple[Context, Decision]:
        return context, Decision.allow()


class SyncLayer:
    name: str = "sync"
    stage: Stage = "pre"
    fail_mode: FailMode = "open"
    timeout_ms: int = 100

    def process(self, context: Context) -> tuple[Context, Decision]:
        return context, Decision.allow()


class EchoStreamingLayer(AllowLayer):
    stage: Stage = "post"

    async def process_chunk(self, context: Context, chunk: str) -> tuple[str, Decision]:
        return chunk, Decision.allow()

    async def flush(self, context: Context) -> tuple[str, Decision]:
        return "", Decision.allow()


@pytest.mark.parametrize(
    ("actions", "expected"),
    [
        ([], Action.ALLOW),
        ([Action.ALLOW, Action.FLAG], Action.FLAG),
        ([Action.FLAG, Action.TRANSFORM, Action.ALLOW], Action.TRANSFORM),
        ([Action.TRANSFORM, Action.BLOCK, Action.FLAG], Action.BLOCK),
    ],
)
def test_strongest_follows_precedence(actions: list[Action], expected: Action) -> None:
    assert strongest(actions) is expected


def test_decision_helpers() -> None:
    assert Decision.allow().action is Action.ALLOW
    blocked = Decision.block("injection_detected")
    assert blocked.blocks
    assert blocked.reasons == ("injection_detected",)


def test_decision_is_immutable() -> None:
    decision = Decision.flag("possible_injection")
    with pytest.raises(ValidationError):
        decision.action = Action.ALLOW  # type: ignore[misc]


def test_context_defaults_are_not_shared() -> None:
    first, second = make_context(), make_context()
    first.add_finding("sanitization", "pii", label="EMAIL", count=2)
    assert len(first.findings) == 1
    assert second.findings == []


def test_overall_action_uses_trace() -> None:
    context = make_context()
    assert context.overall_action() is Action.ALLOW
    context.trace.append(LayerResult(layer="a", stage="pre", action=Action.TRANSFORM))
    context.trace.append(LayerResult(layer="b", stage="pre", action=Action.FLAG))
    assert context.overall_action() is Action.TRANSFORM


def test_finding_count_cannot_be_negative() -> None:
    with pytest.raises(ValidationError):
        make_context().add_finding("x", "pii", count=-1)


def test_layers_match_the_protocols() -> None:
    assert isinstance(AllowLayer(), Layer)
    assert isinstance(SyncLayer(), Layer)
    assert not supports_streaming(AllowLayer())
    assert isinstance(EchoStreamingLayer(), StreamingLayer)
    assert supports_streaming(EchoStreamingLayer())
