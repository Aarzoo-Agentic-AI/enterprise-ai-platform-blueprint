"""The gateway in the real pipeline, with mock models."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from eap_contracts import Context, Message
from eap_gateway import AdmitLayer, Gateway, GatewayConfig, InMemoryLimiter
from eap_pipeline import AuditLog, Pipeline, PipelineConfig, PipelineResult
from eap_provider_mock import MockProvider, Scenario

PIPELINE = PipelineConfig.model_validate(
    {"pre": ["gateway.admit"], "call": "gateway", "finally": ["audit"]}
)
GATEWAY = GatewayConfig.model_validate(
    {
        "default_route": "chat",
        "targets": {
            "primary": {"zone": "z", "timeout_ms": 5000},
            "backup": {"zone": "z", "timeout_ms": 5000},
        },
        "routes": {"chat": {"targets": ["primary", "backup"], "zones": ["z"], "tenants": ["acme"]}},
    }
)


def pipeline(tmp_path: Path, primary: Scenario, backup: Scenario = "normal") -> Pipeline:
    providers = {
        "primary": MockProvider(primary, name="primary"),
        "backup": MockProvider(backup, name="backup"),
    }
    admit = AdmitLayer(GATEWAY, InMemoryLimiter(5))
    audit = AuditLog(tmp_path / "audit.jsonl")
    return Pipeline(PIPELINE, layers=[admit, audit], call=Gateway(GATEWAY, providers))


def context(**metadata: Any) -> Context:
    return Context(
        request_id="r1",
        tenant_id="acme",
        messages=[Message(role="user", content="hello")],
        metadata=metadata,
    )


def run(pipe: Pipeline, **metadata: Any) -> PipelineResult:
    return asyncio.run(pipe.run(context(**metadata)))


def stream(pipe: Pipeline) -> tuple[str, PipelineResult]:
    async def go() -> tuple[str, PipelineResult]:
        async with pipe.stream(context()) as reply:
            text = "".join([piece async for piece in reply])
        return text, reply.result

    return asyncio.run(go())


def audit(tmp_path: Path) -> dict[str, Any]:
    lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    record: dict[str, Any] = json.loads(lines[-1])
    return record


def test_an_outage_is_invisible_to_the_user_and_visible_in_the_audit_log(tmp_path: Path) -> None:
    pipe = pipeline(tmp_path, "error")
    result = run(pipe)
    assert (result.outcome, result.reply) == ("allowed", "Thanks, I received your message.")
    expected = {
        "provider": "backup",
        "name": "mock-1",
        "attempts": 2,
        "finish_reason": "stop",
    }
    assert audit(tmp_path)["model"] == expected
    text, streamed = stream(pipe)
    assert (text, streamed.outcome) == (result.reply, "allowed")
    assert audit(tmp_path)["model"] == expected


def test_without_an_answer_the_request_ends_as_an_error(tmp_path: Path) -> None:
    pipe = pipeline(tmp_path, "error", "error")
    result = run(pipe)
    assert (result.outcome, result.error, result.status) == ("error", "model_error", 502)
    text, streamed = stream(pipe)
    assert (text, streamed.error) == (result.reply, "model_error")


@pytest.mark.parametrize(("primary", "backup"), [("refused", "normal"), ("error", "refused")])
def test_a_refusal_ends_the_request_as_a_block(
    tmp_path: Path, primary: Scenario, backup: Scenario
) -> None:
    pipe = pipeline(tmp_path, primary, backup)
    result = run(pipe)
    assert (result.outcome, result.error, result.status) == ("blocked", "model_refused", 403)
    assert (audit(tmp_path)["outcome"], audit(tmp_path)["error"]) == ("blocked", "model_refused")
    text, streamed = stream(pipe)
    assert (text, streamed.outcome, streamed.error) == (result.reply, "blocked", "model_refused")


def test_admission_blocks_before_the_model(tmp_path: Path) -> None:
    pipe = pipeline(tmp_path, "normal")
    result = run(pipe, gateway={"route": "other"})
    assert (result.outcome, result.context.trace[0].reasons) == ("blocked", ("model_not_allowed",))
    assert audit(tmp_path)["model"]["provider"] is None
    for _ in range(4):
        assert run(pipe).outcome == "allowed"
    result = run(pipe)
    assert (result.outcome, result.context.trace[0].reasons) == ("blocked", ("rate_limited",))
