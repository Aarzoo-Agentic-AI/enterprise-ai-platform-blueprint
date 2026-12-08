"""A small client for serve.py: streams one reply. `uv run tasks.py ask`."""

from __future__ import annotations

import json
import sys

import httpx

from eap_regulated_chatbot import QUESTION

URL = "http://127.0.0.1:8000/v1/chat/completions"


def main() -> int:
    key = input("Key printed by the server: ").strip()
    question = input(f"Question (Enter for: {QUESTION}): ").strip() or QUESTION
    body = {
        "model": "chat-standard",
        "messages": [{"role": "user", "content": question}],
        "stream": True,
    }
    headers = {"Authorization": f"Bearer {key}"}
    try:
        with httpx.stream("POST", URL, json=body, headers=headers, timeout=30) as response:
            if response.status_code != 200:
                error = json.loads(response.read())["error"]
                print(f"{response.status_code} {error['code']}: {error['message']}")
                return 1
            for line in response.iter_lines():
                if not line.startswith("data: {"):
                    continue
                data = json.loads(line.removeprefix("data: "))
                if "error" in data:
                    print(f"\n{data['error']['code']}: {data['error']['message']}")
                    return 1
                for choice in data["choices"]:
                    print(choice["delta"].get("content", ""), end="", flush=True)
                    if choice["finish_reason"]:
                        print(f"\n(finish_reason: {choice['finish_reason']})")
    except httpx.TransportError as error:
        print(f"No connection ({type(error).__name__}). Is the server running?")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
