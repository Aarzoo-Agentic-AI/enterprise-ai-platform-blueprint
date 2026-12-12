"""The chatbot's settings and how its pipeline is built."""

import asyncio
import re
from pathlib import Path

import yaml

from eap_observability import Layers, LocalCheckpoints, verify
from eap_pipeline import load_config
from eap_regulated_chatbot import (
    CONFIGS,
    QUESTION,
    TENANT,
    build,
    observability,
    request,
    throwaway_signer,
)
from eap_regulated_chatbot.chatbot import SOLUTION, parts

ROW = re.compile(r"^\| `(\w+)` \| (`[\w.]+`|AI Gateway) \| (\w+|–) \| ([^|]+) \|", re.MULTILINE)


def recorder(tmp_path: Path) -> Layers:
    return observability(tmp_path, throwaway_signer())


def test_the_configs_put_the_layers_in_order() -> None:
    config = load_config(CONFIGS / "pipeline.yaml")
    pre = ("gateway.admit", "finops.budget_check", "sanitization", "guardrails.input")
    assert config.pre == ("observability.audit_gate", *pre)  # no audit, no answer
    assert config.call == "gateway"
    assert config.post == ("guardrails.output", "sanitization.detokenize")
    assert config.finally_ == ("finops.meter", "observability.trace", "observability.audit")


def test_a_customer_question_is_answered_and_audited(tmp_path: Path) -> None:
    signer = throwaway_signer()
    layers = observability(tmp_path, signer)
    pipeline = build(recorder=layers)
    for number in range(3):
        result = asyncio.run(pipeline.run(request(f"t-{number}", QUESTION)))
        assert (result.outcome, result.status) == ("allowed", 200)
        assert result.context.tenant_id == TENANT
    chain = layers.audit.writer.chain
    assert chain.startswith("chatbot-")
    layers.audit.writer.close()
    checkpoints = LocalCheckpoints(tmp_path / "audit-checkpoints")
    [report] = verify(tmp_path / "audit", checkpoints, signer)
    assert (report.chain, report.intact, report.records, report.unprotected) == (chain, True, 3, 0)


def test_the_support_team_may_not_use_the_frontier_route(tmp_path: Path) -> None:
    pipeline = build(recorder=recorder(tmp_path))
    result = asyncio.run(pipeline.run(request("t-2", QUESTION, route="chat-frontier")))
    assert result.outcome == "blocked"
    assert result.context.usage.attempts == 0


def test_the_readme_table_has_each_layers_real_settings(tmp_path: Path) -> None:
    readme = (SOLUTION / "README.md").read_text(encoding="utf-8")
    rows = ROW.findall(readme)
    layers, _ = parts(recorder=recorder(tmp_path))
    built = [(x.stage, f"`{x.name}`", x.fail_mode, f"{x.timeout_ms:,} ms") for x in layers]
    assert [row for row in rows if row[1] != "AI Gateway"] == built
    gateway = yaml.safe_load((CONFIGS / "gateway.yaml").read_text(encoding="utf-8"))
    (each,) = {target["timeout_ms"] for target in gateway["gateway"]["targets"].values()}
    total = load_config(CONFIGS / "pipeline.yaml").call_timeout_ms
    timeout = f"{each:,} ms per model, {total:,} ms in all"
    assert [row for row in rows if row[1] == "AI Gateway"] == [("call", "AI Gateway", "–", timeout)]
