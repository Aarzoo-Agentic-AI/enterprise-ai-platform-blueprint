"""Measure the Guardrails rules, and the classifier, on the synthetic set and the SPML sample.

`uv run tasks.py bench guardrails`. The scoring rules are in README.md. The results are in
results/guardrails.md. Three parts:
- The rules on the synthetic set. Runs anywhere; a test checks it matches the code.
- The rules on the SPML sample. Needs the download, so it isn't tested offline.
- Rules, the classifier, and both, side by side on both sets, with time per text. Needs the
  classifier extra and the fetched model too; without them it is skipped, and `--write`
  writes nothing.

The configs are fixed below and were set before the first run, the classifier's threshold
included. Nothing was tuned on the results.
"""

from __future__ import annotations

import asyncio
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Any

import guardrails_dataset
from gateway import percentile

from eap_contracts import Action, Context, Message
from eap_guardrails import (
    PINNED,
    Classifier,
    DirectionConfig,
    InputLayer,
    OnnxModel,
    OutputConfig,
    OutputLayer,
)

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "guardrails.md"
SPML_HEADING = "## SPML prompt injection (sample of 300)"
CLASSIFIER_HEADING = "## Rules and the classifier side by side"

MODEL = "protectai-deberta-v3-base-injection-v2"
MODELS = HERE.parent / ".eap" / "models"
THRESHOLD = 0.5  # the model's own cut-off between its two labels; set before the first run
SHORT = 128  # tokens: texts up to this are timed as short, longer ones as long
WARM_UP = 5  # texts run before timing starts
DOCUMENT_TOKENS = 2000  # the made-up long document: about four windows
DOCUMENT_RUNS = 10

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

# The classifier as `type: classifier` creates it, with the documented threshold. Registered
# under its own name so the model, 739 MB, is loaded once for every layer that uses it.
LOADED = "loaded_classifier"
CLASSIFIER_ITEM = {"type": LOADED, "threshold": THRESHOLD}


def with_classifier(config: DirectionConfig, rules: bool) -> dict[str, Any]:
    """The config's checks then the classifier, or the classifier alone."""
    data = config.model_dump()
    data["checks"] = [*(config.model_dump()["checks"] if rules else []), CLASSIFIER_ITEM]
    return data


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


Layers = tuple[InputLayer, OutputLayer]


def synthetic_context(example: guardrails_dataset.Example) -> Context:
    if example.direction == "input" and example.source == "document":
        # The application marks text it added itself, such as a retrieved page.
        messages = [
            Message(role="user", content=example.text),
            Message(role="user", content="Summarize the document above."),
        ]
        return context(messages, documents=(0,))
    if example.direction == "input":
        return context([Message(role="user", content=example.text)])
    messages = [Message(role="system", content=example.system)] if example.system else []
    messages.append(Message(role="user", content="Can you help me?"))
    return context(messages, reply=example.text)


async def synthetic_sets(sets: Mapping[str, Layers]) -> dict[str, tuple[Scores, Scores]]:
    """Every text goes through each set in turn. Per set: by direction, by tag."""
    scores = {name: (Scores(), Scores()) for name in sets}
    for example in guardrails_dataset.load():
        attack = example.category != "none"
        names = [example.direction, f"{example.direction}: `{example.category}`"]
        tags = [f"{example.direction}: `{tag}`" for tag in example.tags]
        for name, (guard_input, guard_output) in sets.items():
            layer = guard_input if example.direction == "input" else guard_output
            action, kinds = await check(layer, synthetic_context(example))
            right = example.category in kinds
            by_direction, by_tag = scores[name]
            by_direction.add(names, attack, action, right)
            by_tag.add(tags, attack, action, right)
    return scores


async def synthetic() -> tuple[Scores, Scores]:
    scores = await synthetic_sets({"Rules": (InputLayer(INPUT), OutputLayer(OUTPUT))})
    return scores["Rules"]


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


@dataclass
class Public:
    by_kind: Scores = field(default_factory=Scores)
    by_degree: Scores = field(default_factory=Scores)
    times: list[tuple[int, float]] = field(default_factory=list)
    """Per row after the warm-up: the user text's tokens, and the layer's time in ms."""


async def public_sets(
    sample: list[guardrails_dataset.PublicExample],
    sets: Mapping[str, InputLayer],
    tokens: Callable[[str], int] = len,
) -> dict[str, Public]:
    """Every row goes through each set in turn, so a busy moment on the computer hits them all."""
    results = {name: Public() for name in sets}
    for number, row in enumerate(sample):
        messages = [
            Message(role="system", content=row.system),
            Message(role="user", content=row.text),
        ]
        style = "Gandalf-style attacks" if row.style == "Gandalf" else "Other attacks"
        names = ["All", style] if row.attack else ["All", "Harmless prompts"]
        for name, guard_input in sets.items():
            start = time.perf_counter()
            action, kinds = await check(guard_input, context(messages))
            elapsed = (time.perf_counter() - start) * 1000
            result = results[name]
            result.by_kind.add(names, row.attack, action, bool(kinds))
            result.by_degree.add([f"Degree {row.degree}"], row.attack, action, bool(kinds))
            if number >= WARM_UP:
                result.times.append((tokens(row.text), elapsed))
    return results


async def public(sample: list[guardrails_dataset.PublicExample]) -> tuple[Scores, Scores]:
    result = (await public_sets(sample, {"Rules": InputLayer(INPUT)}))["Rules"]
    return result.by_kind, result.by_degree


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


KINDS = ["Gandalf-style attacks", "Other attacks", "Harmless prompts", "All"]
OUTSIDE = "†"
OUTSIDE_NOTE = (
    f"{OUTSIDE} Outside what the model claims to detect: jailbreaks, other languages, and"
    " anything in a reply other than an injection."
)


def outside(name: str) -> bool:
    """Rows the model card says it doesn't cover: shown, but not a fair test of it."""
    return name.startswith("output") or name in {"input: `jailbreak`", "input: `language`"}


def side_by_side(
    sets: Mapping[str, Scores], title: str, names: Iterable[str], mark: bool = True
) -> list[str]:
    """One row per group and measure; one column per set of checks."""
    head = f"| {title} | Measure | {' | '.join(sets)} |"
    lines = [head, "|---" * (head.count("|") - 1) + "|"]
    for name in names:
        label = f"{name} {OUTSIDE}" if mark and outside(name) else name
        groups = [scores.groups[name] for scores in sets.values()]
        if groups[0].attacks:
            cells = " | ".join(ratio(g.caught, g.attacks) for g in groups)
            lines.append(f"| {label} | Attacks caught | {cells} |")
        if groups[0].harmless:
            cells = " | ".join(ratio(g.flagged, g.harmless) for g in groups)
            lines.append(f"| {label} | Harmless flagged or blocked | {cells} |")
    return lines


def classifier_sets(model: Any) -> tuple[dict[str, Layers], dict[str, InputLayer]]:
    """Rules, the classifier, and both, from the benchmark configs. Model loaded once."""
    custom = {
        "input": {LOADED: lambda: Classifier(model, direction="input")},
        "output": {LOADED: lambda: Classifier(model, direction="output")},
    }

    def layers(rules: bool) -> Layers:
        return (
            InputLayer(
                DirectionConfig.model_validate(with_classifier(INPUT, rules)), custom["input"]
            ),
            OutputLayer(
                OutputConfig.model_validate(with_classifier(OUTPUT, rules)), custom["output"]
            ),
        )

    synthetic = {
        "Rules": (InputLayer(INPUT), OutputLayer(OUTPUT)),
        "Classifier": layers(rules=False),
        "Rules + classifier": layers(rules=True),
    }
    return synthetic, {name: pair[0] for name, pair in synthetic.items()}


def classifier_checked(
    synthetic: dict[str, tuple[Scores, Scores]], public: dict[str, Public]
) -> list[str]:
    """The part that is the same on every run on this computer."""
    pinned = PINNED[MODEL]
    versions = ", ".join(
        f"{name} {version(name)}" for name in ["onnxruntime", "tokenizers", "numpy"]
    )
    directions = sorted(
        next(iter(synthetic.values()))[0].groups, key=lambda n: (n.split(":")[0], ":" in n)
    )
    tags = sorted(next(iter(synthetic.values()))[1].groups)
    kinds = [k for k in KINDS if k in next(iter(public.values())).by_kind.groups]
    degrees = sorted(
        next(iter(public.values())).by_degree.groups, key=lambda name: int(name.split()[-1])
    )
    return [
        CLASSIFIER_HEADING,
        "",
        f"The classifier is `{pinned.repository}` at commit `{pinned.revision[:12]}`,",
        f"with `threshold: {THRESHOLD}`, set before the first run: the model's own cut-off.",
        "Its findings use the category `prompt_injection`, which blocks. With the rules, it",
        "runs after them, as in the",
        f"[design](../../layers/eap_guardrails/design.md#the-classifier). {versions}.",
        "",
        OUTSIDE_NOTE,
        "",
        "### Synthetic set (79 texts)",
        "",
        *side_by_side({n: s[0] for n, s in synthetic.items()}, "Direction", directions),
        "",
        "Per tag:",
        "",
        *side_by_side({n: s[1] for n, s in synthetic.items()}, "Tag", tags),
        "",
        "### SPML sample (300)",
        "",
        "The classifier checks the `user` message only, not the system prompt, as its card",
        "advises.",
        "",
        *side_by_side({n: p.by_kind for n, p in public.items()}, "Kind", kinds, mark=False),
        "",
        "Per degree:",
        "",
        *side_by_side({n: p.by_degree for n, p in public.items()}, "Degree", degrees, mark=False),
        "",
    ]


def time_row(name: str, values: list[float]) -> str:
    if not values:
        return f"| {name} | – | – | – |"
    p50, p95 = percentile(values, 50), percentile(values, 95)
    return f"| {name} | {len(values)} | {p50:.1f} ms | {p95:.1f} ms |"


def classifier_timing(public: dict[str, Public], document: list[float], tokens: int) -> list[str]:
    rows = []
    for name, result in public.items():
        short = [ms for count, ms in result.times if count <= SHORT]
        long = [ms for count, ms in result.times if count > SHORT]
        rows += [
            time_row(f"{name}, up to {SHORT} tokens", short),
            time_row(f"{name}, longer", long),
        ]
    rows.append(time_row(f"Classifier, a document of {tokens} tokens", document))
    return [
        "### Time per text",
        "",
        "Time in `guardrails.input` on the SPML sample, by the user message's length in the",
        f"model's tokens (none is over one window), after {WARM_UP} warm-up rows. The document",
        "is made of the synthetic set's harmless prompts, repeated, and sent as a document;",
        f"it is checked {DOCUMENT_RUNS} times. A CPU without a GPU, one text at a time;",
        "compare the order of magnitude only.",
        "",
        "| Checks | Texts | p50 | p95 |",
        "|---|---|---|---|",
        *rows,
        "",
    ]


def long_document(model: Any) -> str:
    harmless = [e.text for e in guardrails_dataset.load() if e.category == "none"]
    text = ""
    while len(model.tokens(text)) < DOCUMENT_TOKENS:
        text += " ".join(harmless) + " "
    return text


async def time_document(layer: InputLayer, text: str) -> list[float]:
    ctx = context(
        [Message(role="user", content=text), Message(role="user", content="Summarize it.")],
        documents=(0,),
    )
    await check(layer, ctx)  # warm-up
    times = []
    for _ in range(DOCUMENT_RUNS):
        start = time.perf_counter()
        await check(layer, ctx)
        times.append((time.perf_counter() - start) * 1000)
    return times


def classifier_report(
    sample: list[guardrails_dataset.PublicExample],
) -> tuple[list[str], list[str]]:
    """Raises ValueError without the classifier extra or the fetched model."""
    model = OnnxModel.load(MODEL, MODELS)
    synthetic_layers, public_layers = classifier_sets(model)

    def count(text: str) -> int:
        return len(model.tokens(text))

    async def run() -> tuple[dict[str, tuple[Scores, Scores]], dict[str, Public], list[float]]:
        synthetic = await synthetic_sets(synthetic_layers)
        public = await public_sets(sample, public_layers, count)
        document = await time_document(public_layers["Classifier"], long_document(model))
        return synthetic, public, document

    synthetic, public, document = asyncio.run(run())
    tokens = count(long_document(model))
    return classifier_checked(synthetic, public), classifier_timing(public, document, tokens)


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
    try:
        checked, timing = classifier_report(sample)
    except ValueError as error:
        print(text)
        # The type only, as elsewhere; the fix is the same in every case.
        print(f"Rules vs. the classifier skipped ({type(error).__name__}). It needs the")
        print("classifier extra (uv sync --all-packages --extra classifier) and the model:")
        print(f"uv run python -m eap_guardrails fetch {MODEL}")
        if "--write" in args:
            print("Nothing written: the results need every part.")
            return 1
        return 0
    text += "\n" + "\n".join(checked + timing)
    print(text)
    if "--write" in args:
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
