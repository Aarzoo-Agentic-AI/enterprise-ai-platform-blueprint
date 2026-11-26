import asyncio
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from eap_contracts import Action, Completion, Context, Decision, FailMode, Layer, Message, Stage
from eap_pipeline import (
    AuditLog,
    DirectCall,
    Pipeline,
    PipelineConfig,
    PipelineResult,
    PipelineSetupError,
    audit_record,
    load_config,
)
from eap_provider_mock import MockProvider

Behaviour = Callable[[Context], Any]


class FakeLayer:
    """A layer whose behaviour is a function; it counts how often it ran."""

    def __init__(
        self,
        name: str,
        stage: Stage = "pre",
        behaviour: Behaviour = lambda context: Decision.allow(),
        fail_mode: FailMode = "closed",
        delay_s: float = 0,
        timeout_ms: int = 1000,
    ) -> None:
        self.name: str = name
        self.stage: Stage = stage
        self.fail_mode: FailMode = fail_mode
        self.timeout_ms: int = timeout_ms
        self.behaviour = behaviour
        self.delay_s = delay_s
        self.runs = 0
        self.seen_outcome: str | None = None

    async def process(self, context: Context) -> tuple[Context, Decision]:
        self.runs += 1
        self.seen_outcome = context.outcome
        await asyncio.sleep(self.delay_s)
        return context, self.behaviour(context)


class SyncLayer:
    name: str = "sync"
    stage: Stage = "pre"
    fail_mode: FailMode = "open"
    timeout_ms: int = 1000

    def process(self, context: Context) -> tuple[Context, Decision]:
        context.messages[0].content = "changed"
        return context, Decision.transform("changed")


class SlowSyncLayer(SyncLayer):
    timeout_ms: int = 20

    def process(self, context: Context) -> tuple[Context, Decision]:
        time.sleep(0.2)
        return super().process(context)


class CountingCall(DirectCall):
    runs = 0

    async def call(self, context: Context) -> Completion:
        self.runs += 1
        return await super().call(context)


def make_context(text: str = "Hello") -> Context:
    return Context(
        request_id="req-1", tenant_id="acme", messages=[Message(role="user", content=text)]
    )


def make_pipeline(*layers: Layer, call: DirectCall | None = None, **settings: Any) -> Pipeline:
    stages: dict[str, list[str]] = {"pre": [], "post": [], "finally": []}
    for layer in layers:
        stages[layer.stage].append(layer.name)
    config = PipelineConfig.model_validate({"call": "gateway", **stages, **settings})
    return Pipeline(config, layers, call or DirectCall(MockProvider()))


def run(*layers: Layer, text: str = "Hello", **options: Any) -> PipelineResult:
    return asyncio.run(make_pipeline(*layers, **options).run(make_context(text)))


def boom(context: Context) -> Decision:
    context.messages[0].content = "half changed"
    raise RuntimeError("secret prompt text")


# --- Allowed and blocked requests


def test_allowed_request_runs_every_stage_in_order() -> None:
    result = run(FakeLayer("a"), FakeLayer("b"), FakeLayer("c", "post"), FakeLayer("d", "finally"))
    assert (result.outcome, result.status) == ("allowed", 200)
    assert result.reply == "Thanks, I received your message."
    assert [step.layer for step in result.context.trace] == ["a", "b", "c", "d"]
    assert result.context.usage.provider == "mock"


def test_pre_block_skips_the_model_but_not_finally() -> None:
    blocker = FakeLayer("blocker", behaviour=lambda c: Decision.block("no"))
    later, post, last = FakeLayer("later"), FakeLayer("post", "post"), FakeLayer("f", "finally")
    call = CountingCall(MockProvider())
    result = run(blocker, later, post, last, call=call)
    assert (result.outcome, result.status) == ("blocked", 403)
    assert (call.runs, later.runs, post.runs, last.runs) == (0, 0, 0, 1)
    assert last.seen_outcome == "blocked"


def test_post_block_hides_the_model_reply() -> None:
    blocker = FakeLayer("blocker", "post", lambda c: Decision.block("unsafe"))
    result = run(blocker, text="[mock:unsafe]")
    assert result.status == 403
    assert "MOCK_UNSAFE_CONTENT" not in result.reply
    assert result.context.usage.output_tokens > 0


def test_the_next_layer_and_the_model_get_the_transformed_context() -> None:
    def mask(context: Context) -> Decision:
        context.messages[0].content = "I'm <PERSON_1>"
        context.add_finding("mask", kind="pii", label="PERSON")
        return Decision.transform("masked")

    original = make_context("I'm Jane Doe")
    result = asyncio.run(make_pipeline(FakeLayer("mask", behaviour=mask)).run(original))
    assert result.reply == "Thanks, I will use <PERSON_1>."
    assert [finding.label for finding in result.context.findings] == ["PERSON"]
    assert result.context.overall_action() is Action.TRANSFORM
    assert original.messages[0].content == "I'm Jane Doe"


def test_custom_block_message() -> None:
    result = run(
        FakeLayer("blocker", behaviour=lambda c: Decision.block("no")),
        on_block={"status": 400, "message_template": "mine"},
        messages={"mine": "Not here."},
    )
    assert (result.status, result.reply) == (400, "Not here.")


# --- Failing layers


@pytest.mark.parametrize(
    ("fail_mode", "outcome", "action"),
    [("closed", "blocked", Action.BLOCK), ("open", "allowed", Action.FLAG)],
)
@pytest.mark.parametrize("reason", ["layer_error", "layer_timeout"])
def test_fail_mode(fail_mode: FailMode, outcome: str, action: Action, reason: str) -> None:
    if reason == "layer_error":
        layer = FakeLayer("bad", behaviour=boom, fail_mode=fail_mode)
    else:
        layer = FakeLayer("bad", delay_s=5, timeout_ms=20, fail_mode=fail_mode)
    result = run(layer)
    step = result.context.trace[0]
    assert (result.outcome, step.action, step.reasons) == (outcome, action, (reason,))
    assert step.failed
    assert result.context.messages[0].content == "Hello"  # the half-made change is dropped


def test_a_timeout_error_raised_by_the_layer_itself_is_a_layer_error() -> None:
    def raise_timeout(context: Context) -> Decision:
        raise TimeoutError

    result = run(FakeLayer("bad", behaviour=raise_timeout))
    assert result.context.trace[0].reasons == ("layer_error",)


def test_a_wrong_return_value_is_a_layer_error() -> None:
    result = run(FakeLayer("bad", behaviour=lambda c: "allow"))
    assert (result.outcome, result.context.trace[0].reasons) == ("blocked", ("layer_error",))


def test_failures_are_logged_without_the_exception_text(caplog: pytest.LogCaptureFixture) -> None:
    run(FakeLayer("bad", behaviour=boom))
    assert "RuntimeError" in caplog.text
    assert "secret prompt text" not in caplog.text


def test_sync_layers_run_in_a_thread() -> None:
    assert run(SyncLayer()).context.messages[0].content == "changed"


def test_a_timed_out_sync_layer_cannot_change_the_request_later() -> None:
    # asyncio.run waits for the thread, so the late change has happened by now.
    result = run(SlowSyncLayer())
    assert result.context.trace[0].reasons == ("layer_timeout",)
    assert result.context.messages[0].content == "Hello"


# --- The model call


def test_model_error_skips_post_but_not_finally() -> None:
    post, last = FakeLayer("post", "post"), FakeLayer("f", "finally")
    result = run(post, last, text="[mock:error]")
    assert (result.outcome, result.status, result.error) == ("error", 502, "model_error")
    assert (post.runs, last.runs, last.seen_outcome) == (0, 1, "error")


def test_a_refusal_is_a_block_by_the_model() -> None:
    post, last = FakeLayer("post", "post"), FakeLayer("f", "finally")
    result = run(post, last, text="[mock:refused]")
    assert (result.outcome, result.status, result.error) == ("blocked", 403, "model_refused")
    assert "try again" not in result.reply
    assert (post.runs, last.runs, last.seen_outcome) == (0, 1, "blocked")


def test_model_timeout() -> None:
    call = DirectCall(MockProvider(delay_ms=5000))
    assert run(call=call, call_timeout_ms=20).error == "model_timeout"


def test_a_post_layer_that_removes_the_reply_is_an_error() -> None:
    def remove(context: Context) -> Decision:
        context.response = None
        return Decision.transform("removed")

    result = run(FakeLayer("remove", "post", remove))
    assert (result.outcome, result.error) == ("error", "no_response")


# --- What layers can't do


def test_pipeline_owned_fields_are_protected() -> None:
    def tamper(context: Context) -> Decision:
        context.tenant_id = "other"
        context.request_id = "other"
        context.trace.clear()
        context.outcome = "allowed"
        return Decision.allow()

    result = run(FakeLayer("first"), FakeLayer("tamper", behaviour=tamper))
    assert (result.context.tenant_id, result.context.request_id) == ("acme", "req-1")
    assert [step.layer for step in result.context.trace] == ["first", "tamper"]


def test_a_finally_layer_cannot_block_or_change_the_reply() -> None:
    def meddle(context: Context) -> Decision:
        context.response = Message(role="assistant", content="unchecked")
        return Decision.block("too_late")

    result = run(FakeLayer("meddle", "finally", meddle), FakeLayer("after", "finally"))
    assert (result.outcome, result.reply) == ("allowed", "Thanks, I received your message.")
    step = result.context.trace[0]
    assert (step.action, step.reasons) == (Action.FLAG, ("too_late",))
    assert result.context.trace[1].layer == "after"


# --- Cancellation (for example, the client disconnects)


@pytest.mark.parametrize("cancel_during", ["model", "finally"])
def test_finally_runs_when_the_request_is_cancelled(cancel_during: str) -> None:
    slow = cancel_during == "finally"
    first = FakeLayer("f1", "finally", delay_s=0.2 if slow else 0)
    last = FakeLayer("f2", "finally")
    call = DirectCall(MockProvider(delay_ms=0 if slow else 5000))

    async def scenario() -> None:
        task = asyncio.create_task(make_pipeline(first, last, call=call).run(make_context()))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert (first.runs, last.runs) == (1, 1)
    assert last.seen_outcome == ("allowed" if slow else "error")


def test_concurrent_requests_do_not_mix() -> None:
    pipeline = make_pipeline(FakeLayer("a", delay_s=0.01))

    async def scenario() -> list[PipelineResult]:
        contexts = [make_context(f"<USER_{n}>") for n in range(20)]
        return await asyncio.gather(*(pipeline.run(context) for context in contexts))

    for number, result in enumerate(asyncio.run(scenario())):
        assert f"<USER_{number}>" in result.reply
        assert len(result.context.trace) == 1


# --- Audit


def test_audit_line_has_no_raw_content(tmp_path: Path) -> None:
    file = tmp_path / "logs" / "audit.jsonl"

    def find(context: Context) -> Decision:
        context.metadata["private"] = "jane.doe@example.com"
        context.add_finding("find", kind="pii", label="EMAIL", count=2)
        return Decision.flag("pii_found")

    text = "[mock:pii] Jane Doe, jane.doe@example.com"
    run(FakeLayer("find", behaviour=find), AuditLog(file), text=text)
    line = file.read_text(encoding="utf-8")
    assert "jane" not in line.lower() and "555-0100" not in line
    record = json.loads(line)
    assert record["outcome"] == "allowed"
    assert record["decisions"] == {"find": "flag"}
    assert record["reasons"] == {"find": ["pii_found"]}
    assert record["findings"][0]["count"] == 2
    assert record["tokens"]["output"] > 0
    assert record["latency_ms"]["model"] is not None


def test_audit_records_blocked_and_failed_requests(tmp_path: Path) -> None:
    file = tmp_path / "audit.jsonl"
    run(FakeLayer("no", behaviour=lambda c: Decision.block("bad")), AuditLog(file))
    run(AuditLog(file), text="[mock:error]")
    blocked, failed = (json.loads(line) for line in file.read_text("utf-8").splitlines())
    assert (blocked["outcome"], blocked["reasons"]) == ("blocked", {"no": ["bad"]})
    assert (failed["outcome"], failed["error"]) == ("error", "model_error")


def test_a_broken_audit_log_does_not_fail_the_request(tmp_path: Path) -> None:
    result = run(AuditLog(tmp_path))  # a folder, so writing fails
    assert (result.outcome, result.context.trace[0].failed) == ("allowed", True)


# --- Configuration


def test_load_config_reads_the_example() -> None:
    config = load_config(Path(__file__).parents[1] / "examples" / "pipeline.yaml")
    assert config.call == "gateway"
    assert config.pre[1] == "finops.budget_check"
    assert config.finally_ == ("finops.meter", "audit")


@pytest.mark.parametrize(
    "settings",
    [
        {"pree": ["a"]},
        {"pre": ["a", "a"]},
        {"pre": ["a"], "finally": ["a"]},
        {"call_timeout_ms": 0},
        {"on_block": {"status": 403, "message_template": "missing"}},
    ],
)
def test_bad_config_is_rejected(settings: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PipelineConfig.model_validate({"call": "gateway", **settings})


def test_setup_errors() -> None:
    call = DirectCall(MockProvider())

    def build(layers: list[Layer], **settings: Any) -> None:
        Pipeline(PipelineConfig.model_validate({"call": "gateway", **settings}), layers, call)

    with pytest.raises(PipelineSetupError, match="unknown layer"):
        build([], pre=["missing"])
    with pytest.raises(PipelineSetupError, match="runs in 'post'"):
        build([FakeLayer("a", "post")], pre=["a"])
    with pytest.raises(PipelineSetupError, match="two layers"):
        build([FakeLayer("a"), FakeLayer("a")])
    with pytest.raises(PipelineSetupError, match="timeout_ms"):
        build([FakeLayer("a", timeout_ms=0)])
    with pytest.raises(PipelineSetupError, match="config calls"):
        build([], call="other")


# --- Why the reply ended


@pytest.mark.parametrize(("text", "reason"), [("Hello", "stop"), ("[mock:length]", "length")])
def test_the_finish_reason_is_recorded(text: str, reason: str) -> None:
    assert run(text=text).context.finish_reason == reason


def test_without_a_reply_there_is_no_finish_reason() -> None:
    used = make_context("[mock:error]").model_copy(update={"finish_reason": "stop"})
    assert asyncio.run(make_pipeline().run(used)).context.finish_reason is None


@pytest.mark.parametrize(
    ("meter", "cost"),
    [
        (None, None),
        ("0.5", None),
        (
            {
                "cost": "0.0000445",
                "currency": "USD",
                "priced": True,
                "route": "chat",
                "month": "2026-11",
            },
            {
                "cost": "0.0000445",
                "currency": "USD",
                "priced": True,
                "route": "chat",
                "month": "2026-11",
            },
        ),
        (
            {"cost": "Jane Doe", "currency": "usd", "priced": "yes", "route": "a b", "month": 11},
            {"cost": None, "currency": None, "priced": False, "route": None, "month": None},
        ),
        (
            {"cost": "1e-7", "note": "Secret 4711", "model": "mock-1"},
            {"cost": None, "currency": None, "priced": False, "route": None, "month": None},
        ),
    ],
)
def test_audit_copies_only_checked_cost_fields(meter: Any, cost: Any) -> None:
    context = Context(request_id="r", tenant_id="t", messages=[Message(role="user", content="hi")])
    if meter is not None:
        context.metadata["finops.meter"] = meter
    record = audit_record(context)
    assert record["cost"] == cost
    assert record["caller"] is None
    assert "4711" not in json.dumps(record)
