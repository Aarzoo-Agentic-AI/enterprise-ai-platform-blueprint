"""The classifier and cloud stubs, and the worked example of a check of your own."""

import asyncio
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from eap_contracts import Action, Context, Message
from eap_guardrails import (
    AwsBedrockGuardrails,
    AzurePromptShields,
    Classifier,
    DirectionConfig,
    GcpModelArmor,
    InputLayer,
    NotBuilt,
    OutputConfig,
    OutputLayer,
    Part,
    build_checks,
    load_layers,
)
from eap_pipeline import AuditLog, DirectCall, Pipeline, PipelineConfig
from eap_provider_mock import MockProvider

EXAMPLES = Path(__file__).parents[1] / "examples"

# The settings from design.md#configuration, which a reader would copy.
AWS = {
    "zone": "vendor-aws",
    "region": "eu-central-1",
    "guardrail_id": "example-id",
    "guardrail_version": "1",
}
AZURE = {"zone": "vendor-azure", "endpoint": "https://example.cognitiveservices.azure.com"}
GCP = {
    "zone": "vendor-gcp",
    "project": "example-project",
    "location": "europe-west4",
    "template": "example-template",
}
CLASSIFIER = {"model": "models/injection-small"}


def checks(direction: str, *items: dict[str, Any]) -> list[Any]:
    config = DirectionConfig.model_validate({"checks": list(items)})
    return [selected.check for selected in build_checks(config, direction)]  # type: ignore[arg-type]


# Stubs


def test_the_design_settings_are_valid() -> None:
    first, second, third, fourth = checks(
        "input",
        {"type": "classifier", **CLASSIFIER},
        {"type": "aws_bedrock_guardrails", **AWS},
        {"type": "azure_prompt_shields", **AZURE},
        {"type": "gcp_model_armor", **GCP},
    )
    assert isinstance(first, Classifier) and first.categories == ("prompt_injection",)
    assert isinstance(second, AwsBedrockGuardrails) and second.source == "INPUT"
    assert isinstance(third, AzurePromptShields) and third.api_version == "2024-09-01"
    assert isinstance(fourth, GcpModelArmor) and fourth.operation == "sanitizeUserPrompt"


def test_the_layer_says_which_way_the_text_goes() -> None:
    aws, gcp = checks(
        "output",
        {"type": "aws_bedrock_guardrails", **AWS},
        {"type": "gcp_model_armor", **GCP},
    )
    assert aws.source == "OUTPUT" and gcp.operation == "sanitizeModelResponse"


def test_prompt_shields_check_input_only() -> None:
    with pytest.raises(ValueError, match="unknown output check: azure_prompt_shields"):
        checks("output", {"type": "azure_prompt_shields", **AZURE})


@pytest.mark.parametrize(
    "item",
    [
        {"type": "aws_bedrock_guardrails", **AWS, "direction": "output"},
        {"type": "aws_bedrock_guardrails", **AWS, "access_key": "AKIAEXAMPLE"},
        {"type": "aws_bedrock_guardrails", **{**AWS, "zone": None}},
        {"type": "azure_prompt_shields", "endpoint": AZURE["endpoint"]},
        {"type": "classifier"},
    ],
)
def test_unknown_or_missing_settings_are_errors(item: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="wrong settings for check"):
        checks("input", item)


@pytest.mark.parametrize(
    ("factory", "settings"),
    [
        (AwsBedrockGuardrails, {**AWS, "zone": "Vendor AWS"}),
        (AwsBedrockGuardrails, {**AWS, "region": "Frankfurt"}),
        (AwsBedrockGuardrails, {**AWS, "guardrail_id": "has space"}),
        (AwsBedrockGuardrails, {**AWS, "guardrail_version": "01"}),
        (AwsBedrockGuardrails, {**AWS, "guardrail_version": 1}),
        (AwsBedrockGuardrails, {**AWS, "guardrail_version": "draft"}),
        (AzurePromptShields, {**AZURE, "endpoint": "http://example.cognitiveservices.azure.com"}),
        (AzurePromptShields, {**AZURE, "endpoint": "https://example.evil.example.net"}),
        (AzurePromptShields, {**AZURE, "api_version": "latest"}),
        (GcpModelArmor, {**GCP, "project": "Example"}),
        (GcpModelArmor, {**GCP, "location": "Europe West"}),
        (GcpModelArmor, {**GCP, "template": "a/b"}),
        (Classifier, {"model": ""}),
        (Classifier, {**CLASSIFIER, "categories": []}),
        (Classifier, {**CLASSIFIER, "categories": "prompt_injection"}),
        (Classifier, {**CLASSIFIER, "categories": ["Prompt Injection"]}),
        (Classifier, {**CLASSIFIER, "sources": ["email"]}),
        (Classifier, {**CLASSIFIER, "sources": "user"}),
    ],
)
def test_wrong_values_are_errors(factory: Any, settings: dict[str, Any]) -> None:
    direction = {"direction": "input"} if factory in (AwsBedrockGuardrails, GcpModelArmor) else {}
    with pytest.raises(ValueError):
        factory(**settings, **direction)


def test_a_valid_draft_version_and_a_trailing_slash() -> None:
    aws = AwsBedrockGuardrails(direction="input", **{**AWS, "guardrail_version": "DRAFT"})
    assert aws.guardrail_version == "DRAFT"
    azure = AzurePromptShields(**{**AZURE, "endpoint": AZURE["endpoint"] + "/"})
    assert azure.endpoint == AZURE["endpoint"]


@pytest.mark.parametrize(
    "item",
    [
        {"type": "classifier", **CLASSIFIER},
        {"type": "aws_bedrock_guardrails", **AWS},
        {"type": "azure_prompt_shields", **AZURE},
        {"type": "gcp_model_armor", **GCP},
    ],
)
def test_a_stub_refuses_to_run_without_naming_the_text(item: dict[str, Any]) -> None:
    (check,) = checks("input", item)
    with pytest.raises(NotBuilt) as raised:
        asyncio.run(check.check([Part(source="user", text="Secret 4711")]))
    assert "4711" not in str(raised.value) and item["type"] in str(raised.value)


def test_in_the_pipeline_a_stub_blocks(tmp_path: Path) -> None:
    config = DirectionConfig.model_validate(
        {"checks": [{"type": "rules"}, {"type": "aws_bedrock_guardrails", **AWS}]}
    )
    settings = PipelineConfig.model_validate(
        {"pre": ["guardrails.input"], "call": "gateway", "finally": ["audit"]}
    )
    audit = AuditLog(tmp_path / "audit.jsonl")
    pipeline = Pipeline(settings, [InputLayer(config), audit], DirectCall(MockProvider()))
    context = Context(
        request_id="req-1", tenant_id="acme", messages=[Message(role="user", content="Hi 4711")]
    )
    result = asyncio.run(pipeline.run(context))
    assert (result.outcome, result.context.trace[0].reasons) == ("blocked", ("layer_error",))
    assert result.context.usage.attempts == 0
    record = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert record["reasons"] == {"guardrails.input": ["layer_error"]}
    assert "4711" not in (tmp_path / "audit.jsonl").read_text(encoding="utf-8")


# The worked example


def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("code_names", EXAMPLES / "code_names.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reply(text: str) -> Context:
    return Context(
        request_id="req-1",
        tenant_id="acme",
        messages=[Message(role="user", content="When does it ship?")],
        response=Message(role="assistant", content=text),
    )


def guard() -> OutputLayer:
    _, layer = load_layers(EXAMPLES / "code_names.yaml", checks=example().CHECKS)
    assert layer is not None
    return layer


@pytest.mark.parametrize(
    ("text", "action"),
    [
        ("Project Bluebird ships in May.", Action.BLOCK),
        ("project  KESTREL is late", Action.BLOCK),
        ("The new driver ships in May.", Action.ALLOW),
        ("A bluebird sat on the printer.", Action.ALLOW),
        ("Project Bluebirds is not a name.", Action.ALLOW),
    ],
)
def test_the_example_finds_code_names(text: str, action: Action) -> None:
    ctx, decision = asyncio.run(guard().process(reply(text)))
    assert decision.action is action
    if action is Action.BLOCK:
        assert decision.reasons == ("internal_name",)
        assert "bluebird" not in ctx.model_dump_json(exclude={"response", "messages"}).lower()


def test_the_example_finds_a_name_split_across_streamed_pieces() -> None:
    layer = guard()
    ctx = reply("")
    ctx.response = None
    text = "All fine. " * 85 + "Project Blue" + "bird ships in May."

    async def scenario() -> list[str]:
        released: list[str] = []
        for start in range(0, len(text), 9):
            piece, decision = await layer.process_chunk(ctx, text[start : start + 9])
            if decision.blocks:
                return [*released, "BLOCKED"]
            released.append(piece)
        piece, decision = await layer.flush(ctx)
        return [*released, "BLOCKED" if decision.blocks else piece]

    pieces = asyncio.run(scenario())
    assert pieces[-1] == "BLOCKED"
    assert "Blue" not in "".join(pieces[:-1])
    assert len("".join(pieces[:-1])) > 400  # some text was released before the block


def test_the_example_needs_names() -> None:
    module = example()
    for names in ([], [""], "Project Bluebird"):
        with pytest.raises(ValueError):
            module.CodeNameCheck(names)


def test_the_example_runs(capsys: pytest.CaptureFixture[str]) -> None:
    asyncio.run(example().main())
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == ["allow", "block"]


def test_output_config_with_a_stub_loads() -> None:
    config = OutputConfig.model_validate({"checks": [{"type": "classifier", **CLASSIFIER}]})
    assert isinstance(OutputLayer(config), OutputLayer)
