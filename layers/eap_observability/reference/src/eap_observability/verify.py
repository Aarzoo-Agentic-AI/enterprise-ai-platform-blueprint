"""Checks chains against their records and their signed checkpoints."""

from __future__ import annotations

import json
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from eap_observability.chain import ZERO, record_hash
from eap_observability.checkpoints import CHAIN, Checkpoint, CheckpointStore, Signer

EXPLAINED = {
    "unreadable": "the line isn't a readable record",
    "wrong_chain": "the record belongs to another chain",
    "edited": "its content doesn't match its hash: the record was changed",
    "sequence": "its sequence number isn't the next one: a record was deleted, inserted, or moved",
    "broken_link": (
        "it doesn't follow the record before it: a record was deleted, inserted, or moved"
    ),
    "bad_start": "the chain's first record doesn't start a chain",
    "unanchored_start": (
        "the oldest record kept doesn't follow a signed checkpoint:"
        " earlier records were removed without one"
    ),
    "unreadable_checkpoint": "a checkpoint can't be read",
    "bad_signature": "a checkpoint's signature doesn't match: forged, or signed with another key",
    "checkpoint_mismatch": (
        "the record doesn't match its signed checkpoint: the chain was rewritten"
    ),
    "records_missing": "a signed checkpoint covers records that are gone: records were deleted",
    "chain_missing": "checkpoints exist, but the chain's records are gone",
}


@dataclass(frozen=True)
class Problem:
    kind: str
    seq: int | None = None
    where: str = ""
    """File name and line, never a full path."""

    def explain(self) -> str:
        at = f"record {self.seq}" if self.seq is not None else "the chain"
        place = f" ({self.where})" if self.where else ""
        return f"{at}{place}: {EXPLAINED[self.kind]}"


@dataclass
class ChainReport:
    chain: str
    records: int = 0
    checkpoints: int = 0
    unprotected: int = 0
    """Records after the last valid checkpoint: these could vanish unnoticed."""
    incomplete_last_line: bool = False
    """The last write was cut off, by a crash for example. Not a sign of tampering."""
    problems: list[Problem] = field(default_factory=list)

    @property
    def intact(self) -> bool:
        return not self.problems


def verify(
    directory: str | Path,
    store: CheckpointStore,
    signer: Signer,
    chains: Collection[str] | None = None,
) -> list[ChainReport]:
    """One report per chain: every chain folder, and every chain the store has heads for.

    `chains` limits the check to those chains, for example the ones signed with one key.
    """
    folder = Path(directory)
    on_disk = (
        sorted(p.name for p in folder.iterdir() if p.is_dir() and CHAIN.fullmatch(p.name))
        if folder.is_dir()
        else []
    )

    def wanted(chain: str) -> bool:
        return chains is None or chain in chains

    reports = [_verify_chain(folder / chain, store, signer) for chain in on_disk if wanted(chain)]
    for chain in store.chains():
        if wanted(chain) and chain not in on_disk:
            reports.append(ChainReport(chain, problems=[Problem("chain_missing")]))
    return sorted(reports, key=lambda report: report.chain)


def _verify_chain(folder: Path, store: CheckpointStore, signer: Signer) -> ChainReport:
    report = ChainReport(folder.name)
    try:
        heads = store.heads(folder.name)
    except (ValidationError, ValueError, OSError):
        report.problems.append(Problem("unreadable_checkpoint"))
        return report
    valid = {head.seq: head for head in heads if head.valid(signer)}
    for head in heads:
        if head.seq not in valid:
            report.problems.append(Problem("bad_signature", head.seq))
    report.checkpoints = len(heads)

    hashes: dict[int, str] = {}
    first = last = 0
    prev = ""
    files = sorted(folder.glob("*.jsonl"))
    for index, path in enumerate(files):
        data = path.read_bytes()
        lines = data.split(b"\n")
        if lines[-1] == b"":
            lines.pop()
        elif index == len(files) - 1:
            lines.pop()  # cut off mid-write: reported, not counted as tampering
            report.incomplete_last_line = True
        for number, line in enumerate(lines, start=1):
            where = f"{path.name} line {number}"
            problem = _check(_parse(line), folder.name, last, prev, valid, where)
            if problem:
                report.problems.append(problem)
                return report  # what follows a break can't be trusted
            record = json.loads(line)
            last, prev = record["seq"], record["hash"]
            first = first or last
            hashes[last] = prev
            report.records += 1

    for seq, head in sorted(valid.items()):
        if seq > last:
            report.problems.append(Problem("records_missing", seq))
        elif seq >= first and hashes.get(seq) != head.hash:
            report.problems.append(Problem("checkpoint_mismatch", seq))
    anchored = max((seq for seq in valid if seq <= last), default=0)
    report.unprotected = last - max(anchored, first - 1)
    return report


def _parse(line: bytes) -> dict[str, Any] | None:
    try:
        record = json.loads(line)
    except ValueError:
        return None
    ok = (
        isinstance(record, dict)
        and isinstance(record.get("seq"), int)
        and isinstance(record.get("hash"), str)
        and isinstance(record.get("prev"), str)
    )
    return record if ok else None


def _check(
    record: dict[str, Any] | None,
    chain: str,
    last: int,
    prev: str,
    valid: dict[int, Checkpoint],
    where: str,
) -> Problem | None:
    if record is None:
        return Problem("unreadable", where=where)
    seq = record["seq"]
    if record.get("chain") != chain:
        return Problem("wrong_chain", seq, where)
    if record["hash"] != record_hash(record):
        return Problem("edited", seq, where)
    if not last:  # the oldest record kept
        if seq == 1:
            return None if record["prev"] == ZERO else Problem("bad_start", seq, where)
        head = valid.get(seq - 1)
        if head is None or head.hash != record["prev"]:
            return Problem("unanchored_start", seq, where)
        return None
    if seq != last + 1:
        return Problem("sequence", seq, where)
    if record["prev"] != prev:
        return Problem("broken_link", seq, where)
    return None
