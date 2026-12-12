"""The offline demo runs, and each case ends the way its title says."""

import asyncio
import contextlib
import importlib.util
import io
import json
import re
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

DEMO = Path(__file__).parents[1] / "demo.py"
TOKENIZED = {
    "sanitization": ["pii_tokenized", "instruction_added"],
    "sanitization.detokenize": ["pii_restored"],
}
PERSONAL = ("Jane", "jane.doe")


def load_demo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo", DEMO)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_demo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[str, list[dict[str, Any]], float]:
    demo = load_demo()
    output: list[str] = []
    monkeypatch.setattr(
        "builtins.print", lambda *args, **_: output.append(" ".join(map(str, args)))
    )
    start = time.perf_counter()
    asyncio.run(demo.main(tmp_path))
    seconds = time.perf_counter() - start
    [chain] = (tmp_path / "audit").iterdir()
    lines = [line for path in sorted(chain.glob("*.jsonl")) for line in path.open()]
    return "\n".join(output), [json.loads(line) for line in lines], seconds


@pytest.fixture
def ran(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, list[dict[str, Any]]]:
    output, records, _ = run_demo(tmp_path, monkeypatch)
    return output, records


def test_every_case_ends_as_its_title_says(ran: tuple[str, list[dict[str, Any]]]) -> None:
    _, records = ran
    ended = [(record["outcome"], record["reasons"]) for record in records]
    assert ended == [
        ("allowed", TOKENIZED),
        ("allowed", TOKENIZED),
        ("blocked", {"gateway.admit": ["model_not_allowed"]}),
        ("allowed", TOKENIZED),
        ("blocked", {"guardrails.input": ["prompt_injection"]}),
        ("allowed", {"finops.budget_check": ["budget_warning"], **TOKENIZED}),
        ("blocked", {"finops.budget_check": ["budget_exceeded"]}),
        ("allowed", TOKENIZED),
        ("blocked", {"guardrails.output": ["unsafe_content"]}),
        ("blocked", {"guardrails.output": ["untrusted_link"]}),
    ]
    assert all((r["tenant"], r["caller"]) == ("support", "support-chatbot") for r in records)


def test_personal_data_reaches_only_the_customer(ran: tuple[str, list[dict[str, Any]]]) -> None:
    output, _ = ran
    lines = output.splitlines()
    seen = [line for line in lines if line.startswith("Model saw:")]
    assert len(seen) == 10 and not any(value in line for line in seen for value in PERSONAL)
    assert any("<PERSON_1>" in line and "<EMAIL_1>" in line for line in seen)
    got = [line for line in lines if line.startswith("Customer got:")]
    assert "Thanks, I will use Jane Doe and jane.doe@example.com." in got[0]


def test_the_audit_holds_no_message_text(
    tmp_path: Path, ran: tuple[str, list[dict[str, Any]]]
) -> None:
    _, records = ran
    audit = json.dumps(records)
    assert not any(value in audit for value in (*PERSONAL, "MOCK_UNSAFE", "charged", "Ignore"))


def test_the_client_never_sees_what_was_blocked(ran: tuple[str, list[dict[str, Any]]]) -> None:
    output, _ = ran
    got = [line for line in output.splitlines() if line.startswith("Customer got:")]
    assert not any("MOCK_UNSAFE" in line or "img.example.net" in line for line in got)


def test_a_request_blocked_before_the_model_still_runs_finally(
    ran: tuple[str, list[dict[str, Any]]],
) -> None:
    output, records = ran
    injection = records[4]
    assert injection["model"]["attempts"] == 0 and injection["cost"]["cost"] == "0"
    shown = output.split("in full ---", 1)[1]
    body = shown[shown.index("{") : shown.rindex("}") + 1]
    assert json.loads(body) == injection
    # The demo's trace for that request lists both finally layers after the block.
    case = output.split("--- 5.", 1)[1].split("--- 6.", 1)[0]
    assert re.search(r"pre +guardrails\.input +block", case)
    assert re.search(r"finally +finops\.meter", case)
    assert re.search(r"finally +observability\.audit", case)


def test_every_request_is_in_one_chain_that_verifies(ran: tuple[str, list[dict[str, Any]]]) -> None:
    output, records = ran
    assert [record["seq"] for record in records] == list(range(1, 11))
    assert len({record["chain"] for record in records}) == 1
    assert re.search(r"chatbot-\S+: intact, 10 records, 1 checkpoint, 0 after", output)


def test_the_trace_of_request_1_has_every_layer_and_the_model(
    ran: tuple[str, list[dict[str, Any]]],
) -> None:
    output, records = ran
    trace = output.split("as a trace backend gets it ---", 1)[1].split("---", 1)[0]
    assert "chat mock-1" in trace and "primary, tokens" in trace
    assert "pre observability.audit_gate" in trace and "finally finops.meter" in trace
    assert len({record["trace_id"] for record in records}) == 10  # one per request
    assert not any(value in trace for value in PERSONAL)


def test_every_request_is_priced_and_the_budget_stops_the_model(
    ran: tuple[str, list[dict[str, Any]]],
) -> None:
    output, records = ran
    costs = [record["cost"]["cost"] for record in records]
    called = [record["model"]["attempts"] > 0 for record in records]
    assert all(cost != "0" for cost, was in zip(costs, called, strict=True) if was)
    assert all(cost == "0" for cost, was in zip(costs, called, strict=True) if not was)
    assert called[6] is False  # over the budget: the model was never called
    assert "Over HTTP:     429 insufficient_quota" in output


def test_the_demo_is_quick(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The goal is a clone and the demo in under 5 minutes; the demo itself takes well under 1 s.
    *_, seconds = run_demo(tmp_path, monkeypatch)
    assert seconds < 30


def test_the_saved_transcript_matches_the_demo(tmp_path: Path) -> None:
    demo = load_demo()
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        asyncio.run(demo.main(tmp_path))
    saved = demo.TRANSCRIPT.read_text(encoding="utf-8")
    # Only the last line differs: here, the audit log is in a temporary folder.
    ran, _, last = demo.masked(output.getvalue()).rstrip("\n").rpartition("\n")
    chain = "chatbot-<start time>-<random>"
    assert saved.rstrip("\n") == f"{ran}\nAll 10 records: .eap/audit/{chain}", (
        "run: uv run tasks.py demo --write"
    )
    assert last == f"All 10 records: {chain}"
    assert not re.search(r"\d{4}-\d{2}-\d{2}T|\b20\d\d-\d\d\b", saved)  # nothing left unmasked
