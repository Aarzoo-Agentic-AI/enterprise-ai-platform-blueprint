"""`presidio`: Presidio's analyzer, run locally. Install it with the `presidio` extra.

    uv sync --all-packages --extra presidio

Without the extra, this module still imports, and the detector fails when it is created,
with the command above. The model is loaded once, when the detector is created, which takes
a few seconds; each request then runs the analyzer only.

Two things Presidio does by default are turned off here, because this layer must not leak
the text it checks or reach the network:

- At DEBUG level, Presidio's logger writes words from the text. Its level is raised to
  WARNING, unless the application has already set it to INFO or higher.
- Its email check looks up domain endings with `tldextract`, which downloads a list the first
  time. This detector uses the copy that comes with `tldextract` instead. A spaCy model that
  isn't installed is an error, not a download.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Sequence
from importlib import import_module
from typing import Annotated, Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, StringConstraints

from eap_sanitization.spans import OTHER, Span

INSTALL = "uv sync --all-packages --extra presidio"
LOGGER = "presidio-analyzer"

LABELS: dict[str, str] = {
    "PERSON": "PERSON",
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "LOCATION": "ADDRESS",  # cities and countries too, so more is masked than an address
    "CREDIT_CARD": "CREDIT_CARD",
    "IBAN_CODE": "IBAN",
    "IP_ADDRESS": "IP_ADDRESS",
    "US_SSN": "US_SSN",
}
"""Presidio's entity names, and the labels this repo uses. Others become `OTHER`."""

# Presidio's own default (conf/default.yaml): how spaCy's labels become Presidio's, and the
# spaCy labels that aren't personal data.
SPACY_TO_PRESIDIO = {
    "PER": "PERSON",
    "PERSON": "PERSON",
    "NORP": "NRP",
    "FAC": "LOCATION",
    "LOC": "LOCATION",
    "GPE": "LOCATION",
    "LOCATION": "LOCATION",
    "ORG": "ORGANIZATION",
    "ORGANIZATION": "ORGANIZATION",
    "DATE": "DATE_TIME",
    "TIME": "DATE_TIME",
}
SPACY_IGNORED = [
    "ORGANIZATION",
    "CARDINAL",
    "EVENT",
    "LANGUAGE",
    "LAW",
    "MONEY",
    "ORDINAL",
    "PERCENT",
    "PRODUCT",
    "QUANTITY",
    "WORK_OF_ART",
]

Entity = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]*$")]


class Found(Protocol):
    entity_type: str
    start: int
    end: int
    score: float


class Analyzer(Protocol):
    """The part of Presidio's `AnalyzerEngine` this detector uses."""

    def analyze(self, text: str, language: str, entities: list[str]) -> Sequence[Found]: ...


class PresidioDetector(BaseModel):
    """Finds names and places with a spaCy model, and other data with Presidio's patterns.

    `entities` are Presidio's names, such as `US_PASSPORT`; only these are looked for. Those
    not in `LABELS` are returned as `OTHER`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    language: str = "en"
    spacy_model: str = "en_core_web_lg"
    entities: tuple[Entity, ...] = Field(default=tuple(LABELS), min_length=1)

    _analyzer: Analyzer = PrivateAttr()
    # Presidio doesn't say it is safe to call from several threads at once.
    _lock: threading.Lock = PrivateAttr(default_factory=threading.Lock)

    def model_post_init(self, context: Any) -> None:
        self._analyzer = create_analyzer(self.language, self.spacy_model)

    async def detect(self, text: str) -> list[Span]:
        if not text:
            return []
        # The analyzer is slow, synchronous code: in a thread, the layer's timeout still works.
        found = await asyncio.to_thread(self._analyze, text)
        return [
            Span(
                start=item.start,
                end=item.end,
                label=LABELS.get(item.entity_type, OTHER),
                score=min(max(item.score, 0.0), 1.0),
            )
            for item in found
            if item.end > item.start
        ]

    def _analyze(self, text: str) -> Sequence[Found]:
        with self._lock:
            return self._analyzer.analyze(
                text=text, language=self.language, entities=list(self.entities)
            )


def create_analyzer(language: str, spacy_model: str) -> Analyzer:
    """Presidio's analyzer, with the logging and network changes described above."""
    # Imported by name, so the types are the same whether or not the extra is installed.
    try:
        spacy_util = import_module("spacy.util")
        tldextract = import_module("tldextract")
        presidio = import_module("presidio_analyzer")
        nlp_engine = import_module("presidio_analyzer.nlp_engine")
        recognizers = import_module("presidio_analyzer.predefined_recognizers")
    except ImportError as error:
        raise RuntimeError(f"the presidio detector needs the presidio extra: {INSTALL}") from error

    logger = logging.getLogger(LOGGER)
    if logger.level < logging.INFO:
        logger.setLevel(logging.WARNING)

    if not spacy_util.is_package(spacy_model):
        raise RuntimeError(
            f"spaCy model {spacy_model} isn't installed; the presidio extra installs "
            f"en_core_web_lg: {INSTALL}"
        )

    offline = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)

    email_recognizer: Any = recognizers.EmailRecognizer

    class OfflineEmailRecognizer(email_recognizer):  # type: ignore[misc]
        def validate_result(self, pattern_text: str) -> bool:
            return bool(offline(pattern_text).fqdn != "")

    nlp = nlp_engine.SpacyNlpEngine(
        models=[{"lang_code": language, "model_name": spacy_model}],
        ner_model_configuration=nlp_engine.NerModelConfiguration(
            model_to_presidio_entity_mapping=SPACY_TO_PRESIDIO,
            labels_to_ignore=SPACY_IGNORED,
        ),
    )
    engine = presidio.AnalyzerEngine(nlp_engine=nlp, supported_languages=[language])
    engine.registry.remove_recognizer("EmailRecognizer")
    engine.registry.add_recognizer(OfflineEmailRecognizer(supported_language=language))
    analyzer: Analyzer = engine
    return analyzer
