"""What a detector returns, and how the results of several detectors are combined."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Sequence
from typing import NamedTuple, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

OTHER = "OTHER"
"""For labels an adapter doesn't know. They are kept, never dropped."""


class Span(BaseModel):
    """One piece of personal data: where it is and what it is, never the text itself."""

    model_config = ConfigDict(frozen=True)

    start: int = Field(ge=0)  # Python string positions
    end: int
    label: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")  # becomes part of a token: <EMAIL_1>
    score: float = Field(default=1.0, ge=0, le=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class Detector(Protocol):
    """Finds personal data. Returns an empty list if there is none; raises only on failure."""

    async def detect(self, text: str) -> list[Span]: ...


class Selected(NamedTuple):
    """A detector, with the lowest score to accept from it."""

    detector: Detector
    min_score: float = 0.0


class TextTooLong(ValueError):
    """The text is over the size limit, so it can't be checked."""


async def find(text: str, detectors: Sequence[Selected], max_chars: int = 100_000) -> list[Span]:
    """Run all detectors at once and merge what they find.

    If any detector fails, this fails. Returning the rest would lower protection silently.
    """
    if len(text) > max_chars:
        raise TextTooLong(f"more than {max_chars} characters")
    results = await asyncio.gather(*(selected.detector.detect(text) for selected in detectors))
    spans: list[Span] = []
    for selected, found in zip(detectors, results, strict=True):
        if any(span.end > len(text) for span in found):
            raise ValueError("a detector returned a position outside the text")
        spans += [span for span in found if span.score >= selected.min_score]
    return merge(spans)


def merge(spans: Iterable[Span]) -> list[Span]:
    """Join overlapping spans, so no fragment is left behind.

    The label comes from the longest span, then the highest score.
    """
    groups: list[list[Span]] = []
    end = -1
    for span in sorted(spans, key=lambda s: (s.start, s.end)):
        if span.start < end:
            groups[-1].append(span)
        else:
            groups.append([span])
        end = max(end, span.end)
    return [_join(group) for group in groups]


def _join(group: list[Span]) -> Span:
    best = max(group, key=lambda s: (s.end - s.start, s.score, s.label))
    start = min(span.start for span in group)
    end = max(span.end for span in group)
    return Span(start=start, end=end, label=best.label, score=best.score)
