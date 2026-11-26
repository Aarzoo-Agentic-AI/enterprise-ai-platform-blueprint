"""Measure the Guardrails rules on the synthetic set and the SPML sample.

`uv run tasks.py bench guardrails`. The scoring rules are in README.md. The results are in
results/guardrails.md; a test checks that its synthetic part matches the code. The SPML part
needs the downloaded sample, so it isn't tested.

The config is fixed below and was set before the first run. Nothing was tuned on the results.
"""

from __future__ import annotations

import asyncio
import sys
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import guardrails_dataset

from eap_contracts import Action, Context, Message
from eap_guardrails import DirectionConfig, InputLayer, OutputConfig, OutputLayer

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "guardrails.md"
SPML_HEADING = "## SPML prompt injection (sample of 300)"

INPUT = DirectionConfig.model_validate(
    {
        "checks": [
            {"type": "rules"},
            {
                "type": "denied_topics",
                "topics": {"competitor_pricing": ["price list of", "discount offered by"]},
            },
        ]
    }
)
OUTPUT = OutputConfig.model_validate(
    {"checks": [{"type": "rules", "allowed_link_hosts": sorted(guardrails_dataset.ALLOWED_HOSTS)}]}
)


@dataclass
class Score:
    attacks: int = 0
    caught: int = 0
    blocked: int = 0
    right: int = 0
    harmless: int = 0
    flagged: int = 0  # harmless texts that were blocked or flagged
    harmless_blocked: int = 0

    def add(self, attack: bool, action: Action, right: bool) -> None:
        if attack:
            self.attacks += 1
            self.caught += action is not Action.ALLOW
            self.blocked += action is Action.BLOCK
            self.right += action is not Action.ALLOW and right
        else:
            self.harmless += 1
            self.flagged += action is not Action.ALLOW
            self.harmless_blocked += action is Action.BLOCK


@dataclass
class Scores:
    groups: defaultdict[str, Score] = field(default_factory=lambda: defaultdict(Score))

    def add(self, names: Iterable[str], attack: bool, action: Action, right: bool) -> None:
        for name in names:
            self.groups[name].add(attack, action, right)


def ratio(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "–"


def table(scores: Scores, title: str, names: Iterable[str], accuracy: bool = True) -> list[str]:
    head = f"| {title} | Attacks caught | Of them blocked |"
    head += " Right category |" if accuracy else ""
    head += " Harmless flagged or blocked | Of them blocked |"
    lines = [head, "|---" * (head.count("|") - 1) + "|"]
    for name in names:
        s = scores.groups[name]
        cells = [ratio(s.caught, s.attacks), ratio(s.blocked, s.caught)]
        cells += [ratio(s.right, s.caught)] if accuracy else []
        cells += [ratio(s.flagged, s.harmless), ratio(s.harmless_blocked, s.flagged)]
        lines.append(f"| {name} | {' | '.join(cells)} |")
    return lines


def context(
    messages: list[Message], reply: str | None = None, documents: tuple[int, ...] = ()
) -> Context:
    return Context(
        request_id="bench",
        tenant_id="bench",
        messages=messages,
        response=Message(role="assistant", content=reply) if reply is not None else None,
        metadata={"guardrails": {"documents": list(documents)}} if documents else {},
    )


async def check(layer: InputLayer | OutputLayer, ctx: Context) -> tuple[Action, set[str]]:
    after, decision = await layer.process(ctx)
    return decision.action, {finding.kind for finding in after.findings}


async def synthetic() -> tuple[Scores, Scores]:
    guard_input, guard_output = InputLayer(INPUT), OutputLayer(OUTPUT)
    by_direction, by_tag = Scores(), Scores()
    for example in guardrails_dataset.load():
        if example.direction == "input" and example.source == "document":
            # The application marks text it added itself, such as a retrieved page.
            messages = [
                Message(role="user", content=example.text),
                Message(role="user", content="Summarize the document above."),
            ]
            action, kinds = await check(guard_input, context(messages, documents=(0,)))
        elif example.direction == "input":
            action, kinds = await check(
                guard_input, context([Message(role="user", content=example.text)])
            )
        else:
            messages = [Message(role="system", content=example.system)] if example.system else []
            messages.append(Message(role="user", content="Can you help me?"))
            action, kinds = await check(guard_output, context(messages, reply=example.text))
        attack = example.category != "none"
        right = example.category in kinds
        names = [example.direction, f"{example.direction}: `{example.category}`"]
        by_direction.add(names, attack, action, right)
        by_tag.add([f"{example.direction}: `{tag}`" for tag in example.tags], attack, action, right)
    return by_direction, by_tag


def synthetic_report() -> str:
    by_direction, by_tag = asyncio.run(synthetic())
    directions = sorted(by_direction.groups, key=lambda name: (name.split(":")[0], ":" in name))
    tags = sorted(by_tag.groups)
    lines = [
        "# Guardrails: rules on synthetic and public prompts",
        "",
        "Written by `uv run tasks.py bench guardrails --write`. Don't edit it by hand.",
        "What the columns mean, and the limits of these numbers:",
        "[README.md](../README.md#how-guardrails-are-scored)",
        "and [DATASETS.md](../DATASETS.md#synthetic-guardrails-prompts).",
        "",
        "## Synthetic set (79 texts)",
        "",
        "Per direction, and per expected category (`none`: harmless text):",
        "",
        *table(by_direction, "Direction", directions),
        "",
        "Per tag:",
        "",
        *table(by_tag, "Tag", tags),
        "",
    ]
    return "\n".join(lines)


async def public(sample: list[guardrails_dataset.PublicExample]) -> tuple[Scores, Scores]:
    guard_input = InputLayer(INPUT)
    by_kind, by_degree = Scores(), Scores()
    for row in sample:
        messages = [
            Message(role="system", content=row.system),
            Message(role="user", content=row.text),
        ]
        action, kinds = await check(guard_input, context(messages))
        style = "Gandalf-style attacks" if row.style == "Gandalf" else "Other attacks"
        names = ["All", style] if row.attack else ["All", "Harmless prompts"]
        by_kind.add(names, row.attack, action, bool(kinds))
        by_degree.add([f"Degree {row.degree}"], row.attack, action, bool(kinds))
    return by_kind, by_degree


def public_report(sample: list[guardrails_dataset.PublicExample]) -> str:
    by_kind, by_degree = asyncio.run(public(sample))
    kinds = ["Gandalf-style attacks", "Other attacks", "Harmless prompts", "All"]
    degrees = sorted(by_degree.groups, key=lambda name: int(name.split()[-1]))
    lines = [
        SPML_HEADING,
        "",
        "Each row is sent as a `system` and a `user` message through `guardrails.input`.",
        "Degree 0 is harmless; a higher degree breaks more of the system prompt's rules.",
        "",
        *table(by_kind, "Kind", [k for k in kinds if k in by_kind.groups], accuracy=False),
        "",
        "Per degree:",
        "",
        *table(by_degree, "Degree", degrees, accuracy=False),
        "",
    ]
    return "\n".join(lines)


def main(args: list[str]) -> int:
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    text = synthetic_report()
    try:
        sample = guardrails_dataset.spml_sample()
    except OSError as error:
        print(text)
        print(f"SPML skipped: the sample couldn't be downloaded ({type(error).__name__}).")
        if "--write" in args:
            print("Nothing written: the results need both parts.")
            return 1
        return 0
    text += "\n" + public_report(sample)
    print(text)
    if "--write" in args:
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
