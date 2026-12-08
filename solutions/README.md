# Reference Solutions

End-to-end scenarios that combine several layers into one working solution, with architecture, a sequence diagram, and a runnable demo.

| Solution | Layers used | Status |
|---|---|---|
| [regulated-chatbot/](regulated-chatbot/) | AI Gateway, Sanitization & Tokenization, Guardrails, FinOps | Working: the demo (`uv run tasks.py demo`), the HTTP service, the [architecture and sequence diagrams](regulated-chatbot/#architecture), and the [time per layer](regulated-chatbot/#time-per-layer) |
| `agentic-workflow/` | Adds Agent / Tool Gateway | Planned (v0.4) |
| `internal-rag-assistant/` | Adds retrieval with access control | Planned (v0.5+) |

All solutions run offline with the mock provider, so no API key is needed.
