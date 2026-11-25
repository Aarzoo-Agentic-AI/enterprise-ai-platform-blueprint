from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from eap_sanitization import RegexDetector, SanitizationConfig, Span, build_detectors, load_config

EXAMPLE = Path(__file__).parents[1] / "examples" / "sanitization.yaml"


class Custom:
    def __init__(self, level: int = 1) -> None:
        self.level = level

    async def detect(self, text: str) -> list[Span]:
        return []


def config(*detectors: dict[str, Any], **settings: Any) -> SanitizationConfig:
    return SanitizationConfig.model_validate({"detectors": detectors, **settings})


def test_the_example_file_loads() -> None:
    loaded = load_config(EXAMPLE)
    assert loaded.per_label == {"CREDIT_CARD": "mask"}
    regex, custom = build_detectors(loaded, {"employee_id": Custom})
    assert regex.detector == RegexDetector(known_names=("Jane Doe",))
    assert isinstance(custom.detector, Custom)


def test_defaults_are_the_safe_choices() -> None:
    loaded = config({"type": "regex"})
    assert (loaded.strategy, loaded.scope, loaded.timeout_ms) == ("tokenize", "request", 200)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "sanitization:\n",
        "sanitization:\n  strategy: mask\n",  # no detectors
        "sanitization:\n  detectors: []\n",
        "sanitization:\n  detectors: regex\n",
        "sanitization:\n  detectors: [{type: regex}]\n  stratgy: mask\n",
        "sanitization:\n  detectors: [{type: regex}]\n  strategy: hide\n",
        "sanitization:\n  detectors: [{type: regex}]\n  scope: tenant\n",
        "sanitization:\n  detectors: [{type: regex}]\n  timeout_ms: 0\n",
        "sanitization:\n  detectors: [{type: regex}]\n  per_label: {email: mask}\n",
        "sanitization:\n  detectors: [{type: regex, min_score: 2}]\n",
        "sanitization:\n  detectors: [{min_score: 0.5}]\n",
        "sanitization:\n  detectors: [{type: regex}]\nother: 1\n",
    ],
)
def test_wrong_files_are_errors(tmp_path: Path, text: str) -> None:
    path = tmp_path / "sanitization.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


@pytest.mark.parametrize(
    "detector",
    [
        {"type": "regexp"},
        {"type": "os.system"},
        {"type": "regex", "known_name": ["Ana"]},
        {"type": "regex", "known_names": "Ana"},  # text, not a list
        {"type": "custom", "levels": 2},
        {"type": "aws_comprehend"},  # no region
        {"type": "aws_comprehend", "region": "eu-west-1", "secret_key": "x"},
        {"type": "azure_language", "endpoint": "not a url"},
    ],
)
def test_wrong_detector_settings_are_errors(detector: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        build_detectors(config(detector), {"custom": Custom})


@pytest.mark.parametrize(
    "detector",
    [
        {"type": "presidio", "min_score": 0.5},
        {"type": "aws_comprehend", "region": "eu-west-1", "min_score": 0.8},
        {
            "type": "aws_bedrock",
            "region": "eu-west-1",
            "guardrail_id": "example-id",
            "guardrail_version": "1",
        },
        {"type": "azure_language", "endpoint": "https://example.cognitiveservices.azure.com"},
    ],
)
def test_stubs_accept_their_settings_and_then_refuse_to_run(detector: dict[str, Any]) -> None:
    with pytest.raises(NotImplementedError, match="is a stub"):
        build_detectors(config({"type": "regex"}, detector))


def test_custom_detectors_get_their_settings_and_min_score() -> None:
    (selected,) = build_detectors(
        config({"type": "custom", "level": 3, "min_score": 0.4}), {"custom": Custom}
    )
    assert isinstance(selected.detector, Custom)
    assert (selected.detector.level, selected.min_score) == (3, 0.4)


def test_a_custom_detector_cannot_replace_a_built_in_one() -> None:
    with pytest.raises(ValueError, match="can't replace"):
        build_detectors(config({"type": "regex"}), {"regex": Custom})
