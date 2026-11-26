"""Check the hosted providers against the real services: `uv run --env-file .env tasks.py live`.

It sends one short synthetic prompt to each provider in providers.yaml that has a key, once
whole and once streamed. That costs a little, on your own account. It prints only the result,
the model, and the token counts: no prompt, no reply, and no key.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from eap_contracts import Message, ProviderError, Usage
from eap_provider_hosted import HostedProvider, load_providers

PROVIDERS = Path(__file__).with_name("providers.yaml")
PROMPT = [
    Message(role="system", content="Answer with one word."),
    Message(role="user", content="What colour is a clear sky at noon?"),
]


def tokens(usage: Usage | None) -> str:
    return "no tokens" if usage is None else f"{usage.input_tokens} in, {usage.output_tokens} out"


async def check(provider: HostedProvider) -> bool:
    ok = True
    try:
        reply = await provider.complete(PROMPT)
        found = "text" if reply.text else "no text"
        print(f"  whole:    ok, {found}, {reply.finish_reason}, {tokens(reply.usage)}")
    except ProviderError as error:
        print(f"  whole:    failed, {error.kind}")
        ok = False
    try:
        size, finish, usage = 0, None, None
        async for chunk in provider.stream(PROMPT):
            size += len(chunk.text)
            finish = chunk.finish_reason or finish
            usage = chunk.usage or usage
        found = "text" if size else "no text"
        print(f"  streamed: ok, {found}, {finish}, {tokens(usage)}")
    except ProviderError as error:
        print(f"  streamed: failed, {error.kind}")
        ok = False
    return ok


async def main() -> int:
    providers = load_providers(PROVIDERS, skip_missing_keys=True)
    if not providers:
        print("No keys found. Put them in .env (see .env.example) and use --env-file .env.")
        return 2
    results = []
    for name, provider in providers.items():
        print(f"{name} ({provider.model}):")
        results.append(await check(provider))
        await provider.aclose()
    print(f"{sum(results)} of {len(results)} providers passed.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
