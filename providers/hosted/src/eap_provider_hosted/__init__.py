"""Optional hosted model providers. They send prompts to the vendor you configure."""

from eap_provider_hosted.anthropic import ANTHROPIC, AnthropicProvider
from eap_provider_hosted.config import HostedProvider, load_providers
from eap_provider_hosted.gemini import GEMINI, GeminiProvider
from eap_provider_hosted.http import Vendor
from eap_provider_hosted.openai_chat import GROQ, OPENAI, OpenAIChatProvider

__all__ = [
    "ANTHROPIC",
    "GEMINI",
    "GROQ",
    "OPENAI",
    "AnthropicProvider",
    "GeminiProvider",
    "HostedProvider",
    "OpenAIChatProvider",
    "Vendor",
    "load_providers",
]
