"""Detectors that use a cloud service: stubs for now, planned for v0.2.

A stub checks its settings, then raises when it is created, so a half-finished adapter
can't run unnoticed. design.md shows how each one maps to spans. The working Presidio
detector is in presidio.py.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, HttpUrl

from eap_sanitization.spans import Span


class _Stub(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    def model_post_init(self, context: Any) -> None:
        raise NotImplementedError(f"{type(self).__name__} is a stub; see extension-points.md")

    async def detect(self, text: str) -> list[Span]:
        raise NotImplementedError


class AwsComprehendDetector(_Stub):
    """Cloud: receives the raw text. TODO(extension): call DetectPiiEntities."""

    region: str
    language: str = "en"


class AwsBedrockDetector(_Stub):
    """Cloud: receives the raw text. TODO(extension): call ApplyGuardrail.

    It returns no positions, and its response holds the raw personal data.
    """

    region: str
    guardrail_id: str
    guardrail_version: str


class AzureLanguageDetector(_Stub):
    """Cloud: receives the raw text. TODO(extension): ask for `unicodeCodePoint` positions."""

    endpoint: HttpUrl
    language: str = "en"
