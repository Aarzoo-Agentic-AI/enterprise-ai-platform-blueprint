"""The regulated chatbot: a bank's support chatbot behind the four core layers, with an audit log.

`build()` gives the pipeline, from the settings in `configs/`; `request()` gives one
customer message as the pipeline's input; `observability()` gives the audit and trace layers
that every pipeline of one running copy shares. The demo, the HTTP service, and the tests use
them.
"""

from eap_regulated_chatbot.chatbot import (
    AUDIT_DIR,
    CALLER,
    CHECKPOINTS_DIR,
    CONFIGS,
    QUESTION,
    TENANT,
    build,
    observability,
    request,
    throwaway_signer,
)

__all__ = [
    "AUDIT_DIR",
    "CALLER",
    "CHECKPOINTS_DIR",
    "CONFIGS",
    "QUESTION",
    "TENANT",
    "build",
    "observability",
    "request",
    "throwaway_signer",
]
