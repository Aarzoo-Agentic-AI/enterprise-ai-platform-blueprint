import asyncio
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from eap_gateway.keys import Caller, hash_key, load_keys, new_key

EXAMPLE = Path(__file__).parents[1] / "examples" / "keys.yaml"
HASH = hash_key("a")


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "keys.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def entry(key_hash: str = HASH, rest: str = "tenant_id: acme, principal_id: app") -> str:
    return f'  - {{ hash: "{key_hash}", {rest} }}\n'


def test_finds_the_caller_of_a_hash(tmp_path: Path) -> None:
    text = "keys:\n" + entry() + entry(hash_key("b"), "tenant_id: t, principal_id: p")
    keys = load_keys(write(tmp_path, text))
    assert asyncio.run(keys.find(HASH)) == Caller(tenant_id="acme", principal_id="app")
    assert asyncio.run(keys.find(hash_key("c"))) is None
    found = asyncio.run(keys.find(hash_key("b")))
    assert found is not None and found.tenant_id == "t" and not found.may_send_system


@pytest.mark.parametrize(
    "text",
    [
        "keys: []\n",
        "keys:\n" + entry() + entry(),
        "keys:\n" + entry("eap_a-real-key-pasted-by-mistake"),
        "keys:\n" + entry(HASH.upper()),
        "keys:\n" + entry(rest="tenant_id: acme"),
        "keys:\n" + entry(rest='tenant_id: "", principal_id: app'),
        "keys:\n" + entry(rest="tenant_id: acme, principal_id: app, may_send_systm: true"),
        "other: []\n",
    ],
)
def test_mistakes_are_startup_errors(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValidationError):
        load_keys(write(tmp_path, text))


@pytest.mark.parametrize(
    "rest",
    ["tenant_id: acme, principal_id: app", "tenant_id: acme, principal_id: [app]"],
)
def test_a_pasted_key_is_not_shown_in_the_error(tmp_path: Path, rest: str) -> None:
    key = "eap_a-real-key-pasted-by-mistake"
    with pytest.raises(ValidationError) as error:
        load_keys(write(tmp_path, "keys:\n" + entry(key, rest)))
    assert "hash" in str(error.value)
    assert key not in str(error.value) and key not in repr(error.value)


def test_keys_are_long_random_and_hashed_with_sha256() -> None:
    assert len({new_key() for _ in range(100)}) == 100
    assert len(new_key()) >= 40
    assert hash_key("abc") == hashlib.sha256(b"abc").hexdigest()


def test_the_command_prints_a_key_and_its_hash() -> None:
    command = [sys.executable, "-m", "eap_gateway.keys"]
    lines = subprocess.run(command, capture_output=True, text=True, check=True).stdout.splitlines()
    key, key_hash = (line.split()[-1] for line in lines)
    assert key.startswith("eap_") and hash_key(key) == key_hash


def test_the_example_loads() -> None:
    load_keys(EXAMPLE)
