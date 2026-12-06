import asyncio
import logging
import socket
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import pytest

from eap_sanitization import Span, build_detectors, load_config
from eap_sanitization import presidio as module
from eap_sanitization.presidio import INSTALL, LOGGER, PresidioDetector

EXAMPLE = Path(__file__).parents[1] / "examples" / "presidio.yaml"


@dataclass
class Found:
    entity_type: str
    start: int
    end: int
    score: float


class FakeAnalyzer:
    """Stands in for Presidio, so these tests run without the extra."""

    def __init__(self, found: Sequence[Found] = ()) -> None:
        self.found = list(found)
        self.calls: list[dict[str, Any]] = []
        self.running = 0
        self.most_at_once = 0

    def analyze(self, text: str, language: str, entities: list[str]) -> Sequence[Found]:
        self.running += 1
        self.most_at_once = max(self.most_at_once, self.running)
        time.sleep(0.01)
        self.calls.append({"text": text, "language": language, "entities": entities})
        self.running -= 1
        return self.found


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeAnalyzer:
    analyzer = FakeAnalyzer()
    monkeypatch.setattr(module, "create_analyzer", lambda language, spacy_model: analyzer)
    return analyzer


def test_presidio_names_become_this_repos_labels(fake: FakeAnalyzer) -> None:
    text = "Maya, maya@example.com, Springfield, X1234567"
    fake.found = [
        Found("PERSON", 0, 4, 0.85),
        Found("EMAIL_ADDRESS", 6, 22, 1.0),
        Found("LOCATION", 24, 35, 0.85),
        Found("US_PASSPORT", 37, 45, 0.4),
    ]
    spans = asyncio.run(PresidioDetector(entities=("PERSON", "US_PASSPORT")).detect(text))
    assert spans == [
        Span(start=0, end=4, label="PERSON", score=0.85),
        Span(start=6, end=22, label="EMAIL", score=1.0),
        Span(start=24, end=35, label="ADDRESS", score=0.85),
        Span(start=37, end=45, label="OTHER", score=0.4),  # not in the mapping: kept
    ]


def test_it_asks_only_for_the_chosen_entities_in_the_chosen_language(fake: FakeAnalyzer) -> None:
    asyncio.run(PresidioDetector().detect("hello"))
    asyncio.run(PresidioDetector(language="de", entities=("PERSON",)).detect("hallo"))
    assert fake.calls == [
        {"text": "hello", "language": "en", "entities": list(module.LABELS)},
        {"text": "hallo", "language": "de", "entities": ["PERSON"]},
    ]


def test_scores_are_kept_between_0_and_1_and_empty_results_are_skipped(
    fake: FakeAnalyzer,
) -> None:
    fake.found = [Found("PERSON", 0, 2, 1.2), Found("PERSON", 3, 5, -0.1), Found("PERSON", 6, 6, 1)]
    spans = asyncio.run(PresidioDetector().detect("ab cd ef"))
    assert [(span.start, span.score) for span in spans] == [(0, 1.0), (3, 0.0)]


def test_empty_text_is_not_sent(fake: FakeAnalyzer) -> None:
    assert asyncio.run(PresidioDetector().detect("")) == []
    assert fake.calls == []


def test_requests_at_the_same_time_use_the_analyzer_one_after_another(
    fake: FakeAnalyzer,
) -> None:
    detector = PresidioDetector()

    async def several() -> None:
        await asyncio.gather(*(detector.detect(f"text {n}") for n in range(5)))

    asyncio.run(several())
    assert (len(fake.calls), fake.most_at_once) == (5, 1)


def test_the_analyzer_is_created_once_per_detector(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[tuple[str, str]] = []

    def create(language: str, spacy_model: str) -> FakeAnalyzer:
        created.append((language, spacy_model))
        return FakeAnalyzer()

    monkeypatch.setattr(module, "create_analyzer", create)
    detector = PresidioDetector(spacy_model="en_core_web_sm")
    asyncio.run(detector.detect("one"))
    asyncio.run(detector.detect("two"))
    assert created == [("en", "en_core_web_sm")]


def test_the_config_file_chooses_it_with_its_settings(fake: FakeAnalyzer) -> None:
    regex, presidio = build_detectors(load_config(EXAMPLE))
    assert isinstance(presidio.detector, PresidioDetector)
    assert (presidio.detector.language, presidio.min_score) == ("en", 0.5)


@pytest.mark.parametrize(
    "settings",
    [
        {"entities": []},
        {"entities": ["email_address"]},
        {"entities": "PERSON"},
        {"model": "en_core_web_lg"},  # spacy_model, misspelled
    ],
)
def test_wrong_settings_are_errors(fake: FakeAnalyzer, settings: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        PresidioDetector(**settings)


def test_without_the_extra_it_says_how_to_install_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "presidio_analyzer", None)  # as if not installed
    with pytest.raises(RuntimeError, match="presidio extra") as error:
        PresidioDetector()
    assert INSTALL in str(error.value)


# With the extra installed: the real Presidio and spaCy model. Skipped otherwise.

installed = find_spec("presidio_analyzer") is not None and find_spec("en_core_web_lg") is not None
needs_presidio = pytest.mark.skipif(not installed, reason=f"needs the presidio extra: {INSTALL}")

TEXT = (
    "Hi, I'm Maya Fenwick (maya.fenwick@example.com). Card 4242 4242 4242 4242, "
    "IBAN GB82 WEST 1234 5698 7654 32, SSN 912-34-5678, from 192.0.2.7. I live in Springfield."
)
EXPECTED = {
    ("PERSON", "Maya Fenwick"),
    ("EMAIL", "maya.fenwick@example.com"),
    ("CREDIT_CARD", "4242 4242 4242 4242"),
    ("IBAN", "GB82 WEST 1234 5698 7654 32"),
    ("US_SSN", "912-34-5678"),
    ("IP_ADDRESS", "192.0.2.7"),
    ("ADDRESS", "Springfield"),
}


@pytest.fixture(scope="module")
def real() -> PresidioDetector:
    return PresidioDetector()


@needs_presidio
def test_the_real_analyzer_finds_the_data_at_the_right_positions(real: PresidioDetector) -> None:
    spans = asyncio.run(real.detect(TEXT))
    assert {(span.label, TEXT[span.start : span.end]) for span in spans} == EXPECTED


@needs_presidio
def test_it_runs_offline_and_keeps_the_text_out_of_the_logs(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    attempts: list[object] = []

    def no_network(*args: object, **kwargs: object) -> Any:
        attempts.append(args[:1])
        raise OSError("no network in this test")

    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    logging.getLogger(LOGGER).setLevel(logging.NOTSET)
    caplog.set_level(logging.DEBUG)

    spans = asyncio.run(PresidioDetector().detect(TEXT))  # a new one: nothing loaded before

    assert ("EMAIL", "maya.fenwick@example.com") in {
        (span.label, TEXT[span.start : span.end]) for span in spans
    }
    assert attempts == []
    assert logging.getLogger(LOGGER).level == logging.WARNING
    for value in ("Maya", "Fenwick", "maya.fenwick", "Springfield", "4242"):
        assert value not in caplog.text


@needs_presidio
def test_an_explicit_info_level_is_kept(caplog: pytest.LogCaptureFixture) -> None:
    logging.getLogger(LOGGER).setLevel(logging.INFO)
    try:
        PresidioDetector()
        assert logging.getLogger(LOGGER).level == logging.INFO
    finally:
        logging.getLogger(LOGGER).setLevel(logging.NOTSET)


@needs_presidio
def test_a_missing_spacy_model_is_an_error_not_a_download(monkeypatch: pytest.MonkeyPatch) -> None:
    def download(*args: object, **kwargs: object) -> None:
        raise AssertionError("tried to download a model")

    monkeypatch.setattr(import_module("spacy.cli"), "download", download)
    with pytest.raises(RuntimeError, match="xx_not_installed isn't installed"):
        PresidioDetector(spacy_model="xx_not_installed")


@needs_presidio
def test_the_example_file_runs_with_regex(real: PresidioDetector) -> None:
    regex, presidio = build_detectors(load_config(EXAMPLE))
    spans = asyncio.run(presidio.detector.detect(TEXT))
    assert ("PERSON", "Maya Fenwick") in {(s.label, TEXT[s.start : s.end]) for s in spans}
