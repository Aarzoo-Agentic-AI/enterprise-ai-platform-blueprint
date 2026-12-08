"""The chatbot's settings and how its pipeline is built."""

import asyncio
import re
from pathlib import Path

import yaml

from eap_pipeline import load_config
from eap_regulated_chatbot import CONFIGS, QUESTION, TENANT, build, request
from eap_regulated_chatbot.chatbot import SOLUTION, parts

ROW = re.compile(r"^\| `(\w+)` \| (`[\w.]+`|AI Gateway) \| (\w+|–) \| ([^|]+) \|", re.MULTILINE)


def test_the_configs_put_the_four_layers_in_order() -> None:
    config = load_config(CONFIGS / "pipeline.yaml")
    pre = ("gateway.admit", "finops.budget_check", "sanitization", "guardrails.input")
    assert config.pre == pre
    assert config.call == "gateway"
    assert config.post == ("guardrails.output", "sanitization.detokenize")
    assert config.finally_ == ("finops.meter", "audit")


def test_a_customer_question_is_answered_and_audited(tmp_path: Path) -> None:
    audit = tmp_path / "audit.jsonl"
    result = asyncio.run(build(audit_file=audit).run(request("t-1", QUESTION)))
    assert (result.outcome, result.status) == ("allowed", 200)
    assert result.context.tenant_id == TENANT
    assert len(audit.read_text(encoding="utf-8").splitlines()) == 1


def test_the_support_team_may_not_use_the_frontier_route(tmp_path: Path) -> None:
    pipeline = build(audit_file=tmp_path / "audit.jsonl")
    result = asyncio.run(pipeline.run(request("t-2", QUESTION, route="chat-frontier")))
    assert result.outcome == "blocked"
    assert result.context.usage.attempts == 0


def test_the_readme_table_has_each_layers_real_settings(tmp_path: Path) -> None:
    readme = (SOLUTION / "README.md").read_text(encoding="utf-8")
    rows = ROW.findall(readme)
    layers, _ = parts(audit_file=tmp_path / "audit.jsonl")
    built = [(x.stage, f"`{x.name}`", x.fail_mode, f"{x.timeout_ms:,} ms") for x in layers]
    assert [row for row in rows if row[1] != "AI Gateway"] == built
    gateway = yaml.safe_load((CONFIGS / "gateway.yaml").read_text(encoding="utf-8"))
    (each,) = {target["timeout_ms"] for target in gateway["gateway"]["targets"].values()}
    total = load_config(CONFIGS / "pipeline.yaml").call_timeout_ms
    timeout = f"{each:,} ms per model, {total:,} ms in all"
    assert [row for row in rows if row[1] == "AI Gateway"] == [("call", "AI Gateway", "–", timeout)]
