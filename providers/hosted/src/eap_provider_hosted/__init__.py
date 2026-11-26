"""Optional hosted model providers. They send prompts to the vendor you configure."""

from eap_provider_hosted.config import HostedProvider, load_providers
from eap_provider_hosted.openai_chat import GROQ, OPENAI, OpenAIChatProvider, Vendor

__all__ = ["GROQ", "OPENAI", "HostedProvider", "OpenAIChatProvider", "Vendor", "load_providers"]
