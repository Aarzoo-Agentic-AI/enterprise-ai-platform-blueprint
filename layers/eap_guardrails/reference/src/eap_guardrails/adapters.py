"""Stubs for a classifier and three cloud services. Not built in v0.1.

Each stub checks its settings when the layer is created, so a config file that names one is
tested at startup. Calling it raises `NotBuilt`, and the layer fails closed: a configured
stub blocks every request rather than letting text through unchecked. To finish one, see
extension-points.md.

No credentials go in the settings: each cloud signs in its own standard way (an IAM role, a
managed identity, a service account).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from eap_guardrails.checks import Part, Verdict

Direction = Literal["input", "output"]

_ZONE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9:/._-]{0,255}")
_CATEGORY = re.compile(r"[a-z][a-z0-9_]*")
_AWS_REGION = re.compile(r"[a-z]{2}(?:-[a-z]+)+-[0-9]")
_AWS_VERSION = re.compile(r"DRAFT|[1-9][0-9]{0,7}")  # as the ApplyGuardrail API allows
_AZURE_ENDPOINT = re.compile(r"https://[a-z0-9][a-z0-9-]{0,62}\.cognitiveservices\.azure\.com/?")
_GCP_PROJECT = re.compile(r"[a-z][a-z0-9-]{4,28}[a-z0-9]")
_GCP_LOCATION = re.compile(r"[a-z]+(?:-[a-z]+)*[0-9]*")


class NotBuilt(NotImplementedError):
    """The check is a stub. Its message names the check only, never the text."""


def _need(pattern: re.Pattern[str], value: object, name: str) -> None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"{name} is missing or not valid")


class Classifier:
    """A local model that scores text, such as a small prompt-injection model.

    `model` names it, for example a path or a model ID; `categories` are the categories its
    scores stand for. The layer's `threshold` decides; the classifier only scores.
    """

    def __init__(
        self,
        model: str,
        categories: Sequence[str] = ("prompt_injection",),
        sources: Sequence[str] = ("user", "document"),
    ) -> None:
        _need(_NAME, model, "model")
        if isinstance(categories, str) or not categories:
            raise ValueError("categories must list at least one category")
        for category in categories:
            _need(_CATEGORY, category, "a category")
        known = {"user", "document", "history", "system", "reply"}
        if isinstance(sources, str) or not sources or not set(sources) <= known:
            raise ValueError(f"sources must list some of {sorted(known)}")
        self.model = model
        self.categories = tuple(categories)
        self.sources = tuple(sources)

    async def check(self, parts: Sequence[Part]) -> list[Verdict]:
        raise NotBuilt("classifier is a stub")


class _Cloud:
    """What every cloud check has: the zone the text is sent to."""

    service: str = ""

    def __init__(self, zone: str) -> None:
        _need(_ZONE, zone, "zone")
        self.zone = zone

    async def check(self, parts: Sequence[Part]) -> list[Verdict]:
        raise NotBuilt(f"{self.service} is a stub")


class AwsBedrockGuardrails(_Cloud):
    """Amazon Bedrock Guardrails, `ApplyGuardrail`: `source` is INPUT or OUTPUT, by layer."""

    service = "aws_bedrock_guardrails"

    def __init__(
        self,
        *,
        direction: Direction,
        zone: str,
        region: str,
        guardrail_id: str,
        guardrail_version: str,
    ) -> None:
        super().__init__(zone)
        _need(_AWS_REGION, region, "region")
        _need(_NAME, guardrail_id, "guardrail_id")
        _need(_AWS_VERSION, guardrail_version, "guardrail_version (DRAFT or a number)")
        self.source = "INPUT" if direction == "input" else "OUTPUT"
        self.region = region
        self.guardrail_id = guardrail_id
        self.guardrail_version = guardrail_version


class AzurePromptShields(_Cloud):
    """Azure AI Content Safety Prompt Shields, `text:shieldPrompt`: input only.

    It takes the user's prompt and the documents in separate fields. Azure's harm categories
    for replies are a different operation, and would be a different check.
    """

    service = "azure_prompt_shields"

    def __init__(self, *, zone: str, endpoint: str, api_version: str = "2024-09-01") -> None:
        super().__init__(zone)
        _need(_AZURE_ENDPOINT, endpoint, "endpoint (https://NAME.cognitiveservices.azure.com)")
        _need(re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:-preview)?"), api_version, "api_version")
        self.endpoint = endpoint.rstrip("/")
        self.api_version = api_version


class GcpModelArmor(_Cloud):
    """Google Cloud Model Armor: `sanitizeUserPrompt` for input, `sanitizeModelResponse` for
    output, with the filters of a template."""

    service = "gcp_model_armor"

    def __init__(
        self, *, direction: Direction, zone: str, project: str, location: str, template: str
    ) -> None:
        super().__init__(zone)
        _need(_GCP_PROJECT, project, "project")
        _need(_GCP_LOCATION, location, "location")
        _need(re.compile(r"[A-Za-z0-9_-]{1,63}"), template, "template")
        self.operation = "sanitizeUserPrompt" if direction == "input" else "sanitizeModelResponse"
        self.project = project
        self.location = location
        self.template = template
