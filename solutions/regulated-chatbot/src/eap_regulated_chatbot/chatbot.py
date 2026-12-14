"""Builds the chatbot's pipeline from the settings in `configs/`.

The settings are read from the solution folder, next to `src/`, so this runs from a clone of
the repo (as the workspace installs it), not from a built wheel.
"""

from __future__ import annotations

import secrets
from pathlib import Path

from eap_contracts import Context, Layer, Message, ModelCall, Principal, Provider
from eap_finops import SpendStore
from eap_finops import load_layers as load_finops
from eap_gateway import load_gateway
from eap_guardrails import load_layers as load_guardrails
from eap_observability import HmacSigner, Layers, Signer
from eap_observability import load_layers as load_observability
from eap_pipeline import Pipeline, load_config
from eap_provider_mock import MockProvider, Scenario
from eap_sanitization import load_layers as load_sanitization

SOLUTION = Path(__file__).resolve().parents[2]
CONFIGS = SOLUTION / "configs"
EAP = SOLUTION.parents[1] / ".eap"  # git-ignored
AUDIT_DIR = EAP / "audit"  # one folder per chain
CHECKPOINTS_DIR = EAP / "audit-checkpoints"  # a stand-in: in production, write-once storage

TENANT = "support"  # the bank's support team: one budget, and the routes it may use
CALLER = "support-chatbot"  # the application; over HTTP, its API key says so
QUESTION = "I'm Jane Doe, jane.doe@example.com. Why was I charged $40?"  # synthetic


def throwaway_signer() -> HmacSigner:
    """A signing key that lasts as long as this process, for the demo and the local service.

    A chain signed with it can be verified only while the process runs. In production the key
    comes from the environment variable that `observability.yaml` names, or from a KMS.
    """
    return HmacSigner(secrets.token_bytes(32))


def observability(
    folder: Path = EAP,
    signer: Signer | None = None,
) -> Layers:
    """The audit gate, trace, and audit layers, sharing one new chain in `folder`.

    Build it once and pass it to every `build()`, so every request goes into the same chain.
    Without a `signer`, the key comes from the environment variable the config names.
    """
    return load_observability(
        CONFIGS / "observability.yaml",
        directory=folder / "audit",
        checkpoints=folder / "audit-checkpoints",
        signer=signer,
    )


def build(
    first_model: Scenario = "normal",
    store: SpendStore | None = None,
    recorder: Layers | None = None,
) -> Pipeline:
    """The pipeline, with mock models: `first_model` chooses how the first one behaves.

    `store` holds the spending; without one, each pipeline starts at 0. `recorder` is from
    `observability()`; without one, the pipeline starts its own chain under `.eap/`, signed
    with a throwaway key.
    """
    layers, call = parts(first_model, store, recorder)
    return Pipeline(load_config(CONFIGS / "pipeline.yaml"), layers=layers, call=call)


def parts(
    first_model: Scenario = "normal",
    store: SpendStore | None = None,
    recorder: Layers | None = None,
    model: Provider | None = None,
) -> tuple[list[Layer], ModelCall]:
    """The layers and the model call that `build()` puts together, each from its config.

    `model` replaces the three mock models, as the evaluation gate does with its test model.
    """
    providers: dict[str, Provider] = (
        {"primary": model, "backup": model, "frontier": model}
        if model is not None
        else {
            "primary": MockProvider(first_model, name="primary"),
            "backup": MockProvider(name="backup"),
            "frontier": MockProvider(name="frontier"),
        }
    )
    admit, gateway = load_gateway(CONFIGS / "gateway.yaml", providers)
    sanitize, detokenize = load_sanitization(CONFIGS / "sanitization.yaml")
    guard_input, guard_output = load_guardrails(CONFIGS / "guardrails.yaml")
    budget_check, meter = load_finops(CONFIGS / "finops.yaml", store=store)
    if guard_input is None or guard_output is None:
        raise ValueError("guardrails.yaml must have both input and output checks")
    gate, trace, audit = recorder or observability(signer=throwaway_signer())
    layers: list[Layer] = [
        gate,
        admit,
        budget_check,
        sanitize,
        guard_input,
        guard_output,
        detokenize,
        meter,
        trace,
        audit,
    ]
    return layers, gateway


def request(request_id: str, prompt: str, route: str = "chat-standard") -> Context:
    """One customer message, as the chatbot's backend sends it to the pipeline."""
    return Context(
        request_id=request_id,
        tenant_id=TENANT,
        principal=Principal(id=CALLER),
        messages=[Message(role="user", content=prompt)],
        metadata={"gateway": {"route": route}},
    )
