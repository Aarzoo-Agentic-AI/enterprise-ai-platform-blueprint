"""The two layers in the real pipeline, with the mock model."""

import asyncio
import json
from pathlib import Path

import pytest

from eap_contracts import Context, Message
from eap_pipeline import AuditLog, DirectCall, Pipeline, PipelineConfig, PipelineResult
from eap_provider_mock import MockProvider
from eap_sanitization import (
    DetokenizeLayer,
    InMemoryVault,
    RegexDetector,
    SanitizationConfig,
    SanitizationLayer,
    Selected,
    Span,
)

PROMPT = "I'm Jane Doe, jane.doe@example.com. Why was I charged $40?"
CONFIG = PipelineConfig.model_validate(
    {
        "pre": ["sanitization"],
        "call": "gateway",
        "post": ["sanitization.detokenize"],
        "finally": ["audit"],
    }
)


class Down:
    async def detect(self, text: str) -> list[Span]:
        raise RuntimeError(text)  # a careless detector: the text must not reach the logs


def pipeline(tmp_path: Path, scenario: str = "normal", down: bool = False) -> Pipeline:
    vault = InMemoryVault()
    settings = SanitizationConfig.model_validate({"detectors": [{"type": "regex"}]})
    detectors = [Selected(RegexDetector(known_names=("Jane Doe",)))]
    if down:
        detectors.append(Selected(Down()))
    return Pipeline(
        CONFIG,
        layers=[
            SanitizationLayer(settings, detectors, vault),
            DetokenizeLayer(vault),
            AuditLog(tmp_path / "audit.jsonl"),
        ],
        call=DirectCall(MockProvider(scenario)),  # type: ignore[arg-type]
    )


def context() -> Context:
    return Context(
        request_id="r1", tenant_id="acme", messages=[Message(role="user", content=PROMPT)]
    )


def run(pipe: Pipeline) -> PipelineResult:
    return asyncio.run(pipe.run(context()))


def stream(pipe: Pipeline) -> tuple[str, PipelineResult]:
    async def go() -> tuple[str, PipelineResult]:
        async with pipe.stream(context()) as reply:
            text = "".join([piece async for piece in reply])
        return text, reply.result

    return asyncio.run(go())


@pytest.mark.parametrize("scenario", ["normal", "altered"])
def test_the_model_sees_tokens_and_the_user_sees_values(tmp_path: Path, scenario: str) -> None:
    pipe = pipeline(tmp_path, scenario)
    expected = "Thanks, I will use Jane Doe and jane.doe@example.com."
    result = run(pipe)
    assert result.reply == expected
    assert (
        result.context.messages[-1].content == "I'm <PERSON_1>, <EMAIL_1>. Why was I charged $40?"
    )
    text, streamed = stream(pipe)
    assert text == streamed.reply == expected


def test_the_audit_log_has_labels_and_counts_only(tmp_path: Path) -> None:
    pipe = pipeline(tmp_path)
    run(pipe)
    stream(pipe)
    log = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "Jane" not in log and "jane.doe" not in log
    for line in log.splitlines():
        record = json.loads(line)
        assert record["decisions"] == {
            "sanitization": "transform",
            "sanitization.detokenize": "transform",
        }
        assert [(f["kind"], f["label"], f["count"]) for f in record["findings"]] == [
            ("pii", "PERSON", 1),
            ("pii", "EMAIL", 1),
            ("restored", "", 2),
        ]


def test_a_failing_detector_blocks_the_request(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    result = run(pipeline(tmp_path, down=True))
    assert (result.outcome, result.status) == ("blocked", 403)
    assert result.context.trace[0].reasons == ("layer_error",)
    assert "Jane" not in caplog.text


def test_requests_at_the_same_time_stay_apart(tmp_path: Path) -> None:
    pipe = pipeline(tmp_path)

    async def ask(number: int) -> str:
        message = Message(role="user", content=f"Write to user{number}@example.com")
        request = Context(request_id="same", tenant_id="acme", messages=[message])
        return (await pipe.run(request)).reply

    async def go() -> list[str]:
        return await asyncio.gather(*(ask(number) for number in range(20)))

    for number, reply in enumerate(asyncio.run(go())):
        assert reply == f"Thanks, I will use user{number}@example.com."
