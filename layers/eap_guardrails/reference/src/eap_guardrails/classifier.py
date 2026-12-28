"""`classifier`: a small prompt-injection model, run locally. Install it with the extra:

    uv sync --all-packages --extra classifier
    uv run python -m eap_guardrails fetch protectai-deberta-v3-base-injection-v2

The config names a model pinned in `PINNED`, never a download address. Its files are fetched
once from the pinned commit, and their SHA-256 hashes are checked every time the check is
created: a file that differs, or is missing, stops the layer from starting. Nothing is
downloaded while requests run, and no weights are stored in this repo.

The check only scores. It splits each text into windows of the model's size, with an
overlap, and returns the highest score; the layer's `threshold` decides. The text is never
put in a verdict, a log, or an error message.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any, Literal, Protocol

from eap_guardrails.checks import Part, Source, Verdict

INSTALL = "uv sync --all-packages --extra classifier"
DIRECTORY = Path(".eap/models")
"""Where fetched models go unless the config says otherwise. git ignores `.eap/`."""

Direction = Literal["input", "output"]

SOURCES: dict[Direction, frozenset[Source]] = {
    "input": frozenset({"user", "document", "history", "tool"}),
    "output": frozenset({"reply", "tool_call"}),
}
DEFAULT_SOURCES: dict[Direction, tuple[Source, ...]] = {
    "input": ("user", "document", "tool"),
    "output": ("reply",),
}


@dataclass(frozen=True)
class Pinned:
    """A model at one commit, with the hash of every file the check reads."""

    repository: str
    revision: str
    files: dict[str, str]
    """Path in the repository: SHA-256."""
    model_file: str
    tokenizer_file: str
    config_file: str
    labels: tuple[str, ...]
    """The model's labels, in the order of its outputs, as its config names them."""
    attack_label: str
    """The label whose probability is the score."""
    max_tokens: int
    """Tokens per window, with the two special tokens."""
    license: str

    def folder(self, directory: Path, name: str) -> Path:
        return directory / name / self.revision[:12]

    def url(self, path: str) -> str:
        return f"https://huggingface.co/{self.repository}/resolve/{self.revision}/{path}"


PINNED: dict[str, Pinned] = {
    # The model card, its license, and why it was chosen: design.md#the-classifier.
    "protectai-deberta-v3-base-injection-v2": Pinned(
        repository="protectai/deberta-v3-base-prompt-injection-v2",
        revision="90c9989b1a342275dd0d1a95aad283c04e075671",
        files={
            "onnx/model.onnx": ("f0ea7f239f765aedbde7c9e163a7cb38a79c5b8853d3f76db5152172047b228c"),
            "onnx/tokenizer.json": (
                "752fe5f0d5678ad563e1bd2ecc1ddf7a3ba7e2024d0ac1dba1a72975e26dff2f"
            ),
            "onnx/config.json": (
                "3093743035223c46b1497a72e939e56fa0a50afbd7bafbf7eb8aad060b8d23f8"
            ),
        },
        model_file="onnx/model.onnx",
        tokenizer_file="onnx/tokenizer.json",
        config_file="onnx/config.json",
        labels=("SAFE", "INJECTION"),
        attack_label="INJECTION",
        max_tokens=512,
        license="Apache-2.0",
    ),
}
"""The models a config can name. To add one, pin its commit and hashes here, in code."""


class Model(Protocol):
    """What the check needs from a model. `OnnxModel` is the one built here."""

    @property
    def window(self) -> int:
        """Text tokens per window, without special tokens."""
        ...

    def tokens(self, text: str) -> list[int]:
        """The text's token IDs, without special tokens."""
        ...

    def scores(self, windows: Sequence[Sequence[int]]) -> list[float]:
        """For each window of token IDs, the probability that it is an attack."""
        ...


class Classifier:
    """Scores text with a local model, as one category. The layer's `threshold` decides.

    `model` names a model in `PINNED`, fetched into `directory`. Code can pass a `Model`
    instead, such as its own model or a fake in tests; a config file can only name one.
    `sources` are the texts it checks; by default the user's message, documents, and tool
    results for input, and the reply for output. `overlap` is the number of tokens windows
    share, so an attack split by a window's edge is still seen whole in one of them.
    """

    def __init__(
        self,
        model: str | Model,
        *,
        direction: Direction = "input",
        directory: str | None = None,
        category: str = "prompt_injection",
        sources: Sequence[str] | None = None,
        overlap: int = 64,
    ) -> None:
        if not isinstance(category, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", category):
            raise ValueError("category must be a short code such as prompt_injection")
        known = SOURCES[direction]
        chosen = DEFAULT_SOURCES[direction] if sources is None else tuple(sources)
        if isinstance(sources, str) or not chosen or not set(chosen) <= known:
            raise ValueError(f"sources must list some of {sorted(known)}")
        if isinstance(model, str):
            if directory is not None and not isinstance(directory, str):
                raise ValueError("directory must be a path")
            model = OnnxModel.load(model, Path(directory) if directory else DIRECTORY)
        if not isinstance(overlap, int) or not 0 <= overlap < model.window // 2:
            raise ValueError(f"overlap must be from 0 to {model.window // 2 - 1} tokens")
        self.model = model
        self.category = category
        self.sources = frozenset(chosen)
        self.overlap = overlap

    async def check(self, parts: Sequence[Part]) -> list[Verdict]:
        texts = [part.text for part in parts if part.source in self.sources and part.text]
        if not texts:
            return []
        # The model is slow, synchronous code: in a thread, the layer's timeout still works.
        score = await asyncio.to_thread(self._score, texts)
        return [Verdict(category=self.category, score=score)] if score > 0 else []

    def _score(self, texts: Sequence[str]) -> float:
        size = self.model.window
        windows = [w for text in texts for w in split(self.model.tokens(text), size, self.overlap)]
        return max(min(max(score, 0.0), 1.0) for score in self.model.scores(windows))


def split(tokens: Sequence[int], size: int, overlap: int) -> list[Sequence[int]]:
    """Windows of `size` tokens that share `overlap` tokens. A short text is one window."""
    if len(tokens) <= size:
        return [tokens]
    step = size - overlap
    starts = range(0, len(tokens) - overlap, step)
    return [tokens[start : start + size] for start in starts]


class OnnxModel:
    """A pinned model, run with ONNX Runtime on the CPU, after its hashes are checked."""

    BATCH = 8
    """Windows per run: enough to use the CPU, few enough to bound memory for long texts."""

    def __init__(self, session: Any, tokenizer: Any, pinned: Pinned, numpy: Any) -> None:
        self._session = session
        self._tokenizer = tokenizer
        self._numpy = numpy
        self._inputs = {item.name for item in session.get_inputs()}
        if not {"input_ids", "attention_mask"} <= self._inputs:
            raise ValueError("the model doesn't take input_ids and attention_mask")
        self._attack = pinned.labels.index(pinned.attack_label)
        self._max = pinned.max_tokens
        self._cls = _special(tokenizer, "[CLS]")
        self._sep = _special(tokenizer, "[SEP]")
        self._pad = _special(tokenizer, "[PAD]")

    @classmethod
    def load(cls, name: str, directory: Path) -> OnnxModel:
        pinned = PINNED.get(name)
        if pinned is None:
            raise ValueError(f"unknown model: {name} (pinned: {', '.join(sorted(PINNED))})")
        folder = pinned.folder(directory, name)
        verify(pinned, folder, name)
        _check_labels(pinned, folder / pinned.config_file)
        try:
            runtime = import_module("onnxruntime")
            tokenizers = import_module("tokenizers")
            numpy = import_module("numpy")
        except ImportError as error:
            raise ValueError(f"the classifier needs its extra: {INSTALL}") from error
        options = runtime.SessionOptions()
        options.log_severity_level = 3  # errors only: the runtime's own log never sees text
        session = runtime.InferenceSession(
            str(folder / pinned.model_file), options, providers=["CPUExecutionProvider"]
        )
        tokenizer = tokenizers.Tokenizer.from_file(str(folder / pinned.tokenizer_file))
        tokenizer.no_truncation()
        tokenizer.no_padding()
        return cls(session, tokenizer, pinned, numpy)

    @property
    def window(self) -> int:
        return self._max - 2

    def tokens(self, text: str) -> list[int]:
        return list(self._tokenizer.encode(text, add_special_tokens=False).ids)

    def scores(self, windows: Sequence[Sequence[int]]) -> list[float]:
        found: list[float] = []
        for start in range(0, len(windows), self.BATCH):
            found.extend(self._run(windows[start : start + self.BATCH]))
        return found

    def _run(self, windows: Sequence[Sequence[int]]) -> list[float]:
        np = self._numpy
        rows = [[self._cls, *window[: self.window], self._sep] for window in windows]
        width = max(len(row) for row in rows)
        ids = np.full((len(rows), width), self._pad, dtype=np.int64)
        mask = np.zeros((len(rows), width), dtype=np.int64)
        for number, row in enumerate(rows):
            ids[number, : len(row)] = row
            mask[number, : len(row)] = 1
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        (logits,) = self._session.run(None, feed)
        shifted = logits - logits.max(axis=1, keepdims=True)
        probabilities = np.exp(shifted) / np.exp(shifted).sum(axis=1, keepdims=True)
        return [float(value) for value in probabilities[:, self._attack]]


def _special(tokenizer: Any, token: str) -> int:
    found = tokenizer.token_to_id(token)
    if found is None:
        raise ValueError(f"the tokenizer has no {token} token")
    return int(found)


def _check_labels(pinned: Pinned, config: Path) -> None:
    """The model's own config must name the labels in the pinned order."""
    found = json.loads(config.read_text(encoding="utf-8")).get("id2label", {})
    labels = tuple(found.get(str(number)) for number in range(len(found)))
    if labels != pinned.labels:
        raise ValueError("the model's labels differ from the pinned ones")


def fetch(name: str, directory: Path = DIRECTORY) -> Path:
    """Download a pinned model's files once, from its pinned commit. Returns its folder.

    Files already there with the right hash are kept. A file with another hash is never
    kept: it is downloaded to a temporary name and checked before it replaces anything.
    """
    pinned = PINNED.get(name)
    if pinned is None:
        raise ValueError(f"unknown model: {name} (pinned: {', '.join(sorted(PINNED))})")
    folder = pinned.folder(directory, name)
    for path, expected in pinned.files.items():
        file = folder / path
        if file.is_file() and sha256(file) == expected:
            continue
        file.parent.mkdir(parents=True, exist_ok=True)
        part = file.with_name(file.name + ".part")
        with urllib.request.urlopen(pinned.url(path), timeout=60) as response:  # noqa: S310
            with part.open("wb") as out:
                while chunk := response.read(1 << 20):
                    out.write(chunk)
        if sha256(part) != expected:
            part.unlink()
            raise ValueError(f"model {name}: the downloaded {path} has a different SHA-256")
        part.replace(file)
    return folder


def verify(pinned: Pinned, folder: Path, name: str) -> None:
    """Every pinned file is present and has its pinned SHA-256."""
    fetch = f"uv run python -m eap_guardrails fetch {name}"
    for path, expected in pinned.files.items():
        file = folder / path
        if not file.is_file():
            raise ValueError(f"model {name} isn't fetched; run: {fetch}")
        if sha256(file) != expected:
            raise ValueError(f"model {name}: {path} has a different SHA-256 than pinned")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()
