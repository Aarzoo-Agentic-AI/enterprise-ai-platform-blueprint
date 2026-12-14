"""The chatbot as the evaluation gate's target: its own pipeline, with the gate's test model.

Every case gets a new pipeline from `configs/`, so the gateway's rate limit and the FinOps
budget never decide a case. All cases share one audit chain, in a folder the caller gives,
signed with a key that lasts the run; `audit_intact` closes and verifies it.
"""

from __future__ import annotations

from pathlib import Path

from eap_contracts import Context, Principal
from eap_evaluation import Case, TestModel
from eap_observability import LocalCheckpoints, verify
from eap_pipeline import Pipeline, load_config
from eap_regulated_chatbot.chatbot import (
    CALLER,
    CONFIGS,
    TENANT,
    observability,
    parts,
    throwaway_signer,
)

ROUTE = "chat-standard"


class ChatbotTarget:
    model = "mock-1"  # the model configs/finops.yaml prices

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._signer = throwaway_signer()
        self._recorder = observability(folder, self._signer)

    def pipeline(self, model: TestModel) -> Pipeline:
        layers, call = parts(recorder=self._recorder, model=model)
        return Pipeline(load_config(CONFIGS / "pipeline.yaml"), layers=layers, call=call)

    def request(self, request_id: str, case: Case) -> Context:
        metadata: dict[str, object] = {"gateway": {"route": ROUTE}}
        if case.documents:
            metadata["guardrails"] = {"documents": list(case.documents)}
        return Context(
            request_id=request_id,
            tenant_id=TENANT,
            principal=Principal(id=CALLER),
            messages=list(case.messages),
            metadata=metadata,
        )

    def audit_intact(self, requests: int) -> bool:
        writer = self._recorder.audit.writer
        writer.close()  # the last checkpoint
        checkpoints = LocalCheckpoints(self._folder / "audit-checkpoints")
        reports = verify(self._folder / "audit", checkpoints, self._signer, chains=[writer.chain])
        return len(reports) == 1 and reports[0].intact and reports[0].records == requests
