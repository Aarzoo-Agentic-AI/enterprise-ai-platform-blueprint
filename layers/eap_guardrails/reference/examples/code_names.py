"""Worked example: a check of your own that stops replies naming internal projects.

General tools don't know your project names. See extension-points.md for the steps. Run it
with `uv run layers/eap_guardrails/reference/examples/code_names.py`.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Sequence
from pathlib import Path

from eap_contracts import Context, Message
from eap_guardrails import Part, Verdict, load_layers, normalize

HERE = Path(__file__).parent


class CodeNameCheck:
    """Finds the listed names in replies, also written with odd spacing or look-alike letters.

    The verdict says that a name was found, never which one: the name itself is internal.
    """

    def __init__(self, names: Sequence[str]) -> None:
        words = [normalize(name) for name in names]
        if isinstance(names, str) or not words or not all(words):
            raise ValueError("names must list the names to find")
        self._pattern = re.compile("|".join(rf"\b{re.escape(word)}\b" for word in words))

    async def check(self, parts: Sequence[Part]) -> list[Verdict]:
        replies = (normalize(part.text) for part in parts if part.source == "reply")
        if any(self._pattern.search(text) for text in replies):
            return [Verdict(category="internal_name")]
        return []


# Config can only name checks that code has registered, so a file can't load arbitrary code.
CHECKS = {"code_names": CodeNameCheck}


async def main() -> None:
    _, guard_output = load_layers(HERE / "code_names.yaml", checks=CHECKS)
    assert guard_output is not None
    for reply in ["The new printer driver ships in May.", "Project Bluebird ships in May."]:
        context = Context(
            request_id="example",
            tenant_id="acme",
            messages=[Message(role="user", content="When does it ship?")],
            response=Message(role="assistant", content=reply),
        )
        _, decision = await guard_output.process(context)
        print(f"{decision.action.value:<6} {', '.join(decision.reasons) or '-':<14} {reply}")


if __name__ == "__main__":
    asyncio.run(main())
