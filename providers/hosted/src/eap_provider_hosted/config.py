"""Create providers from a YAML file. Keys come from the environment, never from the file."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Literal, Protocol

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from eap_contracts import StreamingProvider
from eap_provider_hosted.openai_chat import GROQ, OPENAI, OpenAIChatProvider, Vendor

Name = Annotated[str, StringConstraints(min_length=1)]

# The kind decides the address and the key, so a config file can't send a key elsewhere.
KINDS: dict[str, Vendor] = {"openai": OPENAI, "groq": GROQ}


class HostedProvider(StreamingProvider, Protocol):
    async def aclose(self) -> None:
        """Close the connections, when the application stops."""
        ...


class _Strict(BaseModel):
    # Errors don't repeat the input: it could be a key pasted into the file by mistake.
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class _Settings(_Strict):
    kind: Literal["openai", "groq"]
    model: Name
    max_output_tokens: int = Field(gt=0)
    """Includes the tokens a reasoning model uses before it answers."""


class _File(_Strict):
    providers: dict[Name, _Settings] = Field(min_length=1)


def load_providers(
    path: str | Path,
    environment: Mapping[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, HostedProvider]:
    """Read a YAML file with one top-level `providers:` key. `transport` is for tests."""
    environment = os.environ if environment is None else environment
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    providers: dict[str, HostedProvider] = {}
    for name, settings in _File.model_validate(data).providers.items():
        vendor = KINDS[settings.kind]
        providers[name] = OpenAIChatProvider(
            vendor,
            environment.get(vendor.key_name, ""),
            name=name,
            model=settings.model,
            max_output_tokens=settings.max_output_tokens,
            transport=transport,
        )
    return providers
