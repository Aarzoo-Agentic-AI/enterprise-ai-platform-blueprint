"""The offline demo runs, and each case ends the way its title says."""

import asyncio
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

DEMO = Path(__file__).parents[1] / "examples" / "demo.py"
TOKENIZED = {
    "sanitization": ["pii_tokenized", "instruction_added"],
    "sanitization.detokenize": ["pii_restored"],
}


def load_demo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo", DEMO)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_demo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[str, list[dict[str, object]]]:
    demo = load_demo()
    monkeypatch.setattr(demo, "AUDIT_FILE", tmp_path / "audit.jsonl")
    output: list[str] = []
    monkeypatch.setattr(
        "builtins.print", lambda *args, **_: output.append(" ".join(map(str, args)))
    )
    asyncio.run(demo.main())
    lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    return "\n".join(output), [json.loads(line) for line in lines]


def test_every_case_ends_as_its_title_says(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, records = run_demo(tmp_path, monkeypatch)
    ended = [(record["outcome"], record["reasons"]) for record in records]
    assert ended == [
        ("allowed", TOKENIZED),
        ("allowed", TOKENIZED),
        ("blocked", {"gateway.admit": ["model_not_allowed"]}),
        ("allowed", TOKENIZED),
        ("blocked", {"guardrails.input": ["prompt_injection"]}),
        ("allowed", TOKENIZED),
        ("blocked", {"guardrails.output": ["unsafe_content"]}),
        ("blocked", {"guardrails.output": ["untrusted_link"]}),
    ]


def test_the_client_never_sees_what_was_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output, records = run_demo(tmp_path, monkeypatch)
    got = [line for line in output.splitlines() if line.startswith("Client got:")]
    assert not any("MOCK_UNSAFE" in line or "img.example.net" in line for line in got)
    assert "Thanks, I will use Jane Doe and jane.doe@example.com." in got[0]
    audit = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "Jane" not in audit and "jane.doe" not in audit and "MOCK_UNSAFE" not in audit
