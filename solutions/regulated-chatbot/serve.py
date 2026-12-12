"""The chatbot's pipeline behind the gateway's HTTP service. `uv run tasks.py serve`.

It listens on this machine only, and makes a new API key on every start. The audit log goes
to `.eap/audit/`, signed with a key that lasts until the server stops.
"""

from __future__ import annotations

import uvicorn

from eap_gateway import load_config
from eap_gateway.keys import Caller, InMemoryKeys, hash_key, new_key
from eap_gateway.service import create_app
from eap_regulated_chatbot import CALLER, CONFIGS, TENANT, build, observability, throwaway_signer

HOST, PORT = "127.0.0.1", 8000


def main() -> None:
    key = new_key()
    caller = Caller(tenant_id=TENANT, principal_id=CALLER)
    keys = InMemoryKeys({hash_key(key): caller})
    recorder = observability(signer=throwaway_signer())
    app = create_app(
        build("normal", recorder=recorder), load_config(CONFIGS / "gateway.yaml"), keys
    )
    print(f"Address: http://{HOST}:{PORT}/v1\nKey:     {key}  (works until you stop the server)")
    print("Try it from a second terminal: uv run tasks.py ask", flush=True)
    try:
        uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
    finally:
        recorder.audit.writer.close()  # the last checkpoint


if __name__ == "__main__":
    main()
