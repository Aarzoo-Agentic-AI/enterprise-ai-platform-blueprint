import json
import threading
from pathlib import Path
from typing import Any

import pytest

from eap_observability import (
    ZERO,
    ChainReport,
    ChainWriter,
    Checkpoint,
    DailyFiles,
    HmacSigner,
    LocalCheckpoints,
    canonical,
    record_hash,
    verify,
)
from eap_observability.__main__ import main

KEY = b"k" * 32
SIGNER = HmacSigner(KEY)
CHAIN = "test-chain"


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def writer(
    tmp_path: Path,
    every_records: int = 10,
    every_seconds: float = 3600,
    store: Any = None,
    clock: Clock | None = None,
) -> ChainWriter:
    return ChainWriter(
        DailyFiles(tmp_path / "chains", CHAIN),
        CHAIN,
        SIGNER,
        store if store is not None else LocalCheckpoints(tmp_path / "checkpoints"),
        every_records=every_records,
        every_seconds=every_seconds,
        clock=clock or Clock(),
    )


def record(i: int, day: str = "2026-12-11") -> dict[str, Any]:
    return {"time": f"{day}T09:00:00.000Z", "request_id": f"req-{i}", "outcome": "allowed"}


def write(tmp_path: Path, count: int = 25, close: bool = True, **settings: Any) -> ChainWriter:
    chain = writer(tmp_path, **settings)
    for i in range(1, count + 1):
        chain.append(record(i))
    if close:
        chain.close()
    return chain


def check(tmp_path: Path, signer: HmacSigner = SIGNER) -> list[ChainReport]:
    return verify(tmp_path / "chains", LocalCheckpoints(tmp_path / "checkpoints"), signer)


def only(tmp_path: Path) -> ChainReport:
    [report] = check(tmp_path)
    return report


def day_file(tmp_path: Path, day: str = "2026-12-11") -> Path:
    return tmp_path / "chains" / CHAIN / f"{day}.jsonl"


def lines(tmp_path: Path) -> list[str]:
    return day_file(tmp_path).read_text(encoding="utf-8").splitlines()


def rewrite(tmp_path: Path, new: list[str]) -> None:
    day_file(tmp_path).write_text("".join(line + "\n" for line in new), encoding="utf-8")


def rehash_from(records: list[dict[str, Any]], start: int) -> None:
    """What someone who can write the file but has no key can do: fix every hash after a change."""
    for index in range(start, len(records)):
        if index:
            records[index]["prev"] = records[index - 1]["hash"]
        records[index]["hash"] = record_hash(records[index])


# The chain


def test_records_are_chained(tmp_path: Path) -> None:
    write(tmp_path, count=3)
    records = [json.loads(line) for line in lines(tmp_path)]
    assert [r["seq"] for r in records] == [1, 2, 3]
    assert records[0]["prev"] == ZERO
    assert [r["prev"] for r in records[1:]] == [r["hash"] for r in records[:-1]]
    for line, r in zip(lines(tmp_path), records, strict=True):
        assert r["hash"] == record_hash(r)
        assert line.encode("utf-8") == canonical(r)  # what is stored is what is hashed
        assert r["chain"] == CHAIN


def test_an_intact_chain_verifies(tmp_path: Path) -> None:
    write(tmp_path)
    report = only(tmp_path)
    assert report.intact
    # Checkpoints at 10 and 20, and at 25 when the writer closes.
    assert (report.records, report.checkpoints, report.unprotected) == (25, 3, 0)


def test_a_checkpoint_is_made_after_a_time_too(tmp_path: Path) -> None:
    clock = Clock()
    chain = writer(tmp_path, every_records=1000, every_seconds=60, clock=clock)
    chain.append(record(1))
    clock.now = 61
    chain.append(record(2))
    assert [head.seq for head in LocalCheckpoints(tmp_path / "checkpoints").heads(CHAIN)] == [2]


# What verify finds


def edit(r: list[dict[str, Any]]) -> None:
    r[4]["request_id"] = "req-changed"


def delete(r: list[dict[str, Any]]) -> None:
    del r[4]


def insert(r: list[dict[str, Any]]) -> None:
    r.insert(5, dict(r[4]))


def swap(r: list[dict[str, Any]]) -> None:
    r[4], r[5] = r[5], r[4]


def edit_and_rehash(r: list[dict[str, Any]]) -> None:
    r[4]["outcome"] = "blocked"
    rehash_from(r, 4)


def delete_and_rehash(r: list[dict[str, Any]]) -> None:
    del r[4]
    for index in range(4, len(r)):
        r[index]["seq"] -= 1
    rehash_from(r, 4)


@pytest.mark.parametrize(
    ("change", "kind", "seq"),
    [
        (edit, "edited", 5),
        (delete, "sequence", 6),
        (insert, "sequence", 5),
        (swap, "sequence", 6),
        (edit_and_rehash, "checkpoint_mismatch", 10),
        (delete_and_rehash, "checkpoint_mismatch", 10),
    ],
)
def test_changes_are_found(tmp_path: Path, change: Any, kind: str, seq: int) -> None:
    write(tmp_path)
    records = [json.loads(line) for line in lines(tmp_path)]
    change(records)
    rewrite(tmp_path, [canonical(r).decode("utf-8") for r in records])
    report = only(tmp_path)
    assert not report.intact
    assert (report.problems[0].kind, report.problems[0].seq) == (kind, seq)


def test_deleting_checkpointed_records_from_the_end_is_found(tmp_path: Path) -> None:
    write(tmp_path)
    rewrite(tmp_path, lines(tmp_path)[:18])  # 19 to 25 gone; 20 and 25 were checkpointed
    assert [(p.kind, p.seq) for p in only(tmp_path).problems] == [
        ("records_missing", 20),
        ("records_missing", 25),
    ]


def test_records_after_the_last_checkpoint_can_vanish_unnoticed(tmp_path: Path) -> None:
    # The limit the design states: the interval is what can disappear.
    write(tmp_path, close=False)  # checkpoints at 10 and 20 only
    assert only(tmp_path).unprotected == 5
    rewrite(tmp_path, lines(tmp_path)[:22])
    report = only(tmp_path)
    assert report.intact
    assert report.unprotected == 2


def test_a_forged_checkpoint_is_found(tmp_path: Path) -> None:
    write(tmp_path)
    path = tmp_path / "checkpoints" / CHAIN / f"{10:012d}.json"
    head = Checkpoint.model_validate_json(path.read_bytes())
    forged = Checkpoint.signed(HmacSigner(b"x" * 32), CHAIN, head.seq, head.hash, head.time)
    path.write_bytes(forged.to_json())
    assert ("bad_signature", 10) in [(p.kind, p.seq) for p in only(tmp_path).problems]


def test_another_key_fails_every_checkpoint(tmp_path: Path) -> None:
    write(tmp_path)
    [report] = check(tmp_path, HmacSigner(b"x" * 32))
    assert [p.kind for p in report.problems] == ["bad_signature"] * 3


def test_a_deleted_chain_is_found(tmp_path: Path) -> None:
    write(tmp_path)
    day_file(tmp_path).unlink()
    (tmp_path / "chains" / CHAIN).rmdir()
    [report] = check(tmp_path)
    assert [p.kind for p in report.problems] == ["chain_missing"]


def test_an_unreadable_line_is_found(tmp_path: Path) -> None:
    write(tmp_path)
    new = lines(tmp_path)
    new[4] = "not json"
    rewrite(tmp_path, new)
    assert only(tmp_path).problems[0].kind == "unreadable"


def test_a_line_cut_off_by_a_crash_is_reported_but_not_tampering(tmp_path: Path) -> None:
    write(tmp_path)
    with day_file(tmp_path).open("ab") as file:
        file.write(b'{"chain":"test-chain","seq":26')
    report = only(tmp_path)
    assert report.intact and report.incomplete_last_line
    assert report.records == 25


# Days and retention


def test_a_new_day_starts_a_new_file_and_continues_the_chain(tmp_path: Path) -> None:
    chain = writer(tmp_path, every_records=1000)
    for i in range(1, 4):
        chain.append(record(i, "2026-12-11"))
    for i in range(4, 7):
        chain.append(record(i, "2026-12-12"))
    chain.close()
    # The last record of the first day was checkpointed when the day changed.
    heads = LocalCheckpoints(tmp_path / "checkpoints").heads(CHAIN)
    assert [head.seq for head in heads] == [3, 6]
    assert only(tmp_path).records == 6

    day_file(tmp_path, "2026-12-11").unlink()  # retention deletes a whole day
    report = only(tmp_path)
    assert report.intact
    assert report.records == 3


def test_removing_old_records_without_a_checkpoint_is_found(tmp_path: Path) -> None:
    chain = writer(tmp_path, every_records=1000)
    for i in range(1, 4):
        chain.append(record(i, "2026-12-11"))
    for i in range(4, 7):
        chain.append(record(i, "2026-12-12"))
    chain.close()
    day_file(tmp_path, "2026-12-11").unlink()
    (tmp_path / "checkpoints" / CHAIN / f"{3:012d}.json").unlink()
    assert only(tmp_path).problems[0].kind == "unanchored_start"


# Requests at the same time


def test_requests_at_the_same_time_get_one_unbroken_chain(tmp_path: Path) -> None:
    chain = writer(tmp_path, every_records=37)

    def many(start: int) -> None:
        for i in range(start, start + 50):
            chain.append(record(i))

    threads = [threading.Thread(target=many, args=(n * 100,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    chain.close()
    assert [json.loads(line)["seq"] for line in lines(tmp_path)] == list(range(1, 401))
    report = only(tmp_path)
    assert report.intact and report.records == 400


# Failures and health


class Down:
    def __init__(self) -> None:
        self.down = True

    def put(self, checkpoint: Checkpoint) -> None:
        if self.down:
            raise OSError("store down")

    def heads(self, chain: str) -> list[Checkpoint]:
        return []

    def chains(self) -> list[str]:
        return []


def test_checkpoints_that_keep_failing_make_the_log_unhealthy(tmp_path: Path) -> None:
    store, clock = Down(), Clock()
    chain = writer(tmp_path, every_records=1000, every_seconds=60, store=store, clock=clock)
    for attempt in range(1, 4):
        clock.now = attempt * 61
        chain.append(record(attempt))
        assert chain.healthy() == (attempt < 3)
    assert chain.failures["checkpoint"] == 3
    store.down = False
    clock.now = 4 * 61
    chain.append(record(4))
    assert chain.healthy()


def test_a_failed_checkpoint_waits_for_the_next_interval(tmp_path: Path) -> None:
    store, clock = Down(), Clock()
    chain = writer(tmp_path, every_records=2, every_seconds=3600, store=store, clock=clock)
    for i in range(1, 6):
        chain.append(record(i))
    assert chain.failures["checkpoint"] == 2  # at records 2 and 4, not on every record after


class FlakyFiles(DailyFiles):
    def __init__(self, directory: Path, chain: str) -> None:
        super().__init__(directory, chain)
        self.fail = False

    def append(self, day: str, line: bytes) -> None:
        if self.fail:
            raise OSError("disk full")
        super().append(day, line)


def test_a_failed_write_makes_the_log_unhealthy_until_one_succeeds(tmp_path: Path) -> None:
    files = FlakyFiles(tmp_path / "chains", CHAIN)
    chain = ChainWriter(files, CHAIN, SIGNER, LocalCheckpoints(tmp_path / "checkpoints"))
    chain.append(record(1))
    files.fail = True
    with pytest.raises(OSError):
        chain.append(record(2))
    assert not chain.healthy()
    assert chain.failures["write"] == 1
    files.fail = False
    chain.append(record(3))
    chain.close()
    assert chain.healthy()
    report = only(tmp_path)
    assert report.intact and report.records == 2  # the failed record never got a number


# Keys and checkpoints


def test_a_short_key_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 32 bytes"):
        HmacSigner(b"short")


def test_the_key_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EAP_TEST_KEY", raising=False)
    with pytest.raises(ValueError, match="EAP_TEST_KEY"):
        HmacSigner.from_env("EAP_TEST_KEY")
    monkeypatch.setenv("EAP_TEST_KEY", "k" * 32)
    assert HmacSigner.from_env("EAP_TEST_KEY").key_id == SIGNER.key_id
    assert HmacSigner(b"x" * 32).key_id != SIGNER.key_id
    assert "k" * 8 not in SIGNER.key_id


def test_a_checkpoint_is_never_overwritten(tmp_path: Path) -> None:
    store = LocalCheckpoints(tmp_path)
    head = Checkpoint.signed(SIGNER, CHAIN, 1, ZERO, "2026-12-11T09:00:00.000Z")
    store.put(head)
    with pytest.raises(FileExistsError):
        store.put(head)


def test_a_chain_folder_is_never_reused(tmp_path: Path) -> None:
    DailyFiles(tmp_path, CHAIN)
    with pytest.raises(FileExistsError):
        DailyFiles(tmp_path, CHAIN)


def test_verify_can_check_chosen_chains_only(tmp_path: Path) -> None:
    write(tmp_path)
    other = HmacSigner(b"o" * 32)  # another run, signed with its own key
    old = ChainWriter(
        DailyFiles(tmp_path / "chains", "old-chain"),
        "old-chain",
        other,
        LocalCheckpoints(tmp_path / "checkpoints"),
    )
    old.append(record(1))
    old.close()
    assert {r.chain: r.intact for r in check(tmp_path)} == {CHAIN: True, "old-chain": False}
    store = LocalCheckpoints(tmp_path / "checkpoints")
    [report] = verify(tmp_path / "chains", store, SIGNER, chains=[CHAIN])
    assert (report.chain, report.intact) == (CHAIN, True)
    [gone] = verify(tmp_path / "chains", store, other, chains=["old-chain"])
    assert gone.intact
    assert verify(tmp_path / "chains", store, SIGNER, chains=["no-such-chain"]) == []


# The command


def test_the_command_reports_without_paths_or_contents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EAP_AUDIT_KEY", KEY.decode())
    write(tmp_path)
    args = ["verify", str(tmp_path / "chains"), "--checkpoints", str(tmp_path / "checkpoints")]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert out == f"{CHAIN}: intact, 25 records, 3 checkpoints, 0 after the last checkpoint\n"

    records = [json.loads(line) for line in lines(tmp_path)]
    edit(records)
    rewrite(tmp_path, [canonical(r).decode("utf-8") for r in records])
    assert main(args) == 1
    out = capsys.readouterr().out
    assert out.startswith(f"{CHAIN}: BROKEN at record 5 (2026-12-11.jsonl line 5)")
    assert str(tmp_path) not in out and "req-" not in out


def test_the_command_checks_chosen_chains(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EAP_AUDIT_KEY", KEY.decode())
    write(tmp_path)
    args = ["verify", str(tmp_path / "chains"), "--checkpoints", str(tmp_path / "checkpoints")]
    assert main([*args, "--chain", CHAIN]) == 0
    assert capsys.readouterr().out.startswith(f"{CHAIN}: intact")
    assert main([*args, "--chain", "no-such-chain"]) == 1  # not found is not a pass
    assert (
        capsys.readouterr().out
        == "no-such-chain: not found, neither its records nor its checkpoints\n"
    )


def test_the_command_needs_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("EAP_AUDIT_KEY", raising=False)
    assert main(["verify", str(tmp_path), "--checkpoints", str(tmp_path)]) == 2
    assert "EAP_AUDIT_KEY" in capsys.readouterr().err
