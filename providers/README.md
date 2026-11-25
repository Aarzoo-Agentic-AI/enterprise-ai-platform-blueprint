# Providers

Adapters for model providers, behind one interface.

- **`mock/`:** an offline mock provider, the default for demos and tests. It returns predictable replies, including fake personal data, unsafe content, and altered placeholder tokens, so every layer has something to act on. It can also act like a provider that is down, refuses, or cuts a reply off. Pick a scenario in code or with a marker in the prompt, such as `[mock:pii]`. No API key needed.
- **Real providers:** optional, turned on with environment variables (see `.env.example`).

**Status:** the mock provider returns whole or streamed replies. Its streamed pieces split words and placeholders on purpose.
