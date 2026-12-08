"""The regulated chatbot: a bank's support chatbot behind the four core layers.

`build()` gives the pipeline, from the settings in `configs/`; `request()` gives one
customer message as the pipeline's input. The demo, the HTTP service, and the tests use both.
"""

from eap_regulated_chatbot.chatbot import (
    AUDIT_FILE,
    CALLER,
    CONFIGS,
    QUESTION,
    TENANT,
    build,
    request,
)

__all__ = ["AUDIT_FILE", "CALLER", "CONFIGS", "QUESTION", "TENANT", "build", "request"]
