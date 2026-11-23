# Providers

Adapters for model providers, behind one interface.

- **`mock/`:** an offline mock provider, the default for demos and tests. It returns predictable replies, including fake personal data, unsafe content, and altered placeholder tokens, so every layer has something to act on. It supports streaming. No API key needed.
- **Real providers:** optional, turned on with environment variables (see `.env.example`).

**Status:** the mock provider is planned for Day 4.
