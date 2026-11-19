"""Third test-only mutation kill pass (PR #31 at d622e8d). Behavioral pins only. No product-src changes.

Loopback is not required here. Throwaway keys; example entity only. Each test names the surviving mutant it pins.
"""
from __future__ import annotations

import errno
import json
import os
from pathlib import Path

import pytest

from r0_receiver_util import T0, write_owner

from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import receiver as R


def _digest(tag: str) -> str:
    return (tag * D.REPLAY_DIGEST_BYTES)[: D.REPLAY_DIGEST_BYTES * 2]


def _open_fds() -> int:
    return len(os.listdir("/proc/self/fd"))


def _chain(depth_of_disk_full: int, length: int) -> BaseException:
    """A __cause__ chain of `length` exceptions; the one at `depth_of_disk_full` (0 = outermost) is ENOSPC."""
    excs = []
    for i in range(length):
        excs.append(OSError(errno.ENOSPC, "full") if i == depth_of_disk_full else RuntimeError(f"layer {i}"))
    for outer, inner in zip(excs, excs[1:]):
        outer.__cause__ = inner
    return excs[0]


# --- inbox._disk_full ---

def test_disk_full_reads_the_write_fail_label_only():
    assert I._disk_full(I.Refuse("WRITE_FAIL")) is True
    assert I._disk_full(I.Refuse("inbox")) is False


def test_disk_full_walks_exactly_five_links_of_the_cause_chain():
    assert I._disk_full(_chain(0, 1)) is True
    assert I._disk_full(_chain(4, 6)) is True
    assert I._disk_full(_chain(5, 7)) is False


def test_disk_full_follows_context_only_when_there_is_no_cause():
    implicit = RuntimeError("outer")
    implicit.__context__ = OSError(errno.ENOSPC, "full")
    assert I._disk_full(implicit) is True
    explicit = RuntimeError("outer")
    explicit.__cause__ = ValueError("not disk")
    explicit.__context__ = OSError(errno.ENOSPC, "full")
    assert I._disk_full(explicit) is False


def test_refuse_keeps_its_word_as_the_exception_text():
    exc = I.Refuse("log")
    assert exc.word == "log"
    assert str(exc) == "log"
    assert exc.args == ("log",)


# --- inbox reads ---

def test_require_regular_or_absent_refuses_when_lstat_fails_even_if_the_file_is_fine(tmp_path, monkeypatch):
    path = write_owner(tmp_path / "inbox.jsonl", "{}\n")

    def denied(*_a, **_k):
        raise PermissionError(errno.EACCES, "denied")
    monkeypatch.setattr(I.os, "lstat", denied)
    with pytest.raises(I.Refuse) as raised:
        I.require_regular_or_absent(path, "inbox")
    assert raised.value.word == "inbox"


def test_read_bytes_reads_at_most_max_bytes_plus_one_and_closes_its_fd(tmp_path):
    path = write_owner(tmp_path / "f.bin", b"0123456789")
    assert I.read_bytes(path, max_bytes=3) == b"0123"
    before = _open_fds()
    for _ in range(5):
        I.read_bytes(path)
    assert _open_fds() == before


def test_read_rows_skips_a_blank_line_without_adding_none(tmp_path):
    path = write_owner(tmp_path / "inbox.jsonl", '{"a":1}\n\n{"b":2}\n')
    assert I.read_rows(path) == [{"a": 1}, {"b": 2}]


def test_list_accepted_skips_a_bad_json_line_and_a_key_name_list(tmp_path):
    good = {"seq": 1, "kind": "change", "state": "playing", "received_at": "2026-11-18T19:30:00.000000Z"}
    text = "not json\n" + json.dumps(["seq", "kind", "state", "received_at"]) + "\n" + json.dumps(good) + "\n"
    path = write_owner(tmp_path / "inbox.jsonl", text)
    assert I.list_accepted(path) == [good]


# --- inbox._atomic_write ---

def test_atomic_write_tmp_create_disk_full_is_write_fail(tmp_path, monkeypatch):
    """fix3: _atomic_write no longer makes the parent; a disk-full tmp create is still WRITE_FAIL."""
    real_open = os.open

    def full(path, flags, *a, **k):
        if str(path).endswith(".tmp"):
            raise OSError(errno.ENOSPC, "full")
        return real_open(path, flags, *a, **k)
    monkeypatch.setattr(os, "open", full)
    with pytest.raises(I.Refuse) as raised:
        I._atomic_write(tmp_path / "out.jsonl", "x\n")
    assert raised.value.word == "WRITE_FAIL"


def test_atomic_write_tries_eight_tmp_names_then_maps_disk_full_to_write_fail(tmp_path, monkeypatch):
    calls = []

    def full(*_a, **_k):
        calls.append(1)
        raise OSError(errno.ENOSPC, "full")
    monkeypatch.setattr(I.os, "open", full)
    with pytest.raises(I.Refuse) as raised:
        I._atomic_write(tmp_path / "out.jsonl", "x\n")
    assert raised.value.word == "WRITE_FAIL"
    assert len(calls) == 8


def test_atomic_write_fsyncs_closes_and_leaves_an_owner_only_file_under_a_strict_umask(tmp_path, monkeypatch):
    synced = []
    real_fsync = os.fsync

    def spy(fd):
        synced.append(fd)
        return real_fsync(fd)
    monkeypatch.setattr(I.os, "fsync", spy)
    target = tmp_path / "out.jsonl"
    before = _open_fds()
    old = os.umask(0o277)
    try:
        I._atomic_write(target, "x\n")
    finally:
        os.umask(old)
    assert synced, "the tmp file must be fsynced before the rename"
    assert _open_fds() == before
    assert target.read_text() == "x\n"
    assert target.stat().st_mode & 0o777 == 0o600


def test_atomic_write_rename_failure_refuses_and_leaves_no_tmp(tmp_path, monkeypatch):
    def nope(*_a, **_k):
        raise OSError(errno.EXDEV, "planted")
    monkeypatch.setattr(I.os, "replace", nope)
    target = tmp_path / "out.jsonl"
    with pytest.raises(I.Refuse) as raised:
        I._atomic_write(target, "x\n")
    assert raised.value.word == "inbox"
    assert not target.exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


def test_write_rows_of_nothing_refuses_when_the_inbox_cannot_be_unlinked(tmp_path, monkeypatch):
    path = write_owner(tmp_path / "inbox.jsonl", "{}\n")

    def denied(self, *_a, **_k):
        raise PermissionError(errno.EACCES, "denied")
    monkeypatch.setattr(Path, "unlink", denied)
    with pytest.raises(I.Refuse) as raised:
        I.write_rows(path, [])
    assert raised.value.word == "inbox"


# --- inbox.append_erase ---

def test_append_erase_creates_a_missing_parent_fsyncs_and_closes(tmp_path, monkeypatch):
    synced = []
    real_fsync = os.fsync

    def spy(fd):
        synced.append(fd)
        return real_fsync(fd)
    monkeypatch.setattr(I.os, "fsync", spy)
    log = tmp_path / "home" / "guppi-r0" / "erasures.log"
    before = _open_fds()
    I.append_erase(log, now=T0, files_removed=0, records_removed=1, nbytes=2)
    assert _open_fds() == before
    assert synced
    assert json.loads(log.read_text())["records_removed"] == 1


def test_append_erase_disk_full_on_write_is_write_fail(tmp_path, monkeypatch):
    def full(*_a, **_k):
        raise OSError(errno.ENOSPC, "full")
    monkeypatch.setattr(I, "_check_reg", full)
    with pytest.raises(I.Refuse) as raised:
        I.append_erase(tmp_path / "erasures.log", now=T0, files_removed=0, records_removed=1, nbytes=1)
    assert raised.value.word == "WRITE_FAIL"


# --- inbox.purge ---

def test_purge_itself_removes_leftover_tmp_files(tmp_path):
    inbox = tmp_path / "inbox.jsonl"
    leftover = write_owner(tmp_path / "inbox.jsonl.0011223344556677.tmp", "half\n")
    assert I.purge(inbox, tmp_path / "erasures.log", T0) is None
    assert not leftover.exists()


def test_purge_counts_exact_bytes_for_one_old_row_and_for_a_bad_json_line(tmp_path):
    inbox = tmp_path / "inbox.jsonl"
    old = {"received_at": I.fmt_utc(T0 - D.INBOX_RETENTION - D.AHEAD_MAX), "seq": 1}
    line = json.dumps(old, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    write_owner(inbox, line)
    record = I.purge(inbox, tmp_path / "erasures.log", T0)
    assert record["records_removed"] == 1
    assert record["bytes"] == len(line.encode())
    write_owner(inbox, "this is not json\n")
    record = I.purge(inbox, tmp_path / "erasures.log", T0)
    assert record["records_removed"] == 1
    assert record["bytes"] == len(b"null\n")


# --- receiver helpers ---

def test_no_duplicates_refuses_a_repeated_key():
    with pytest.raises(ValueError):
        R._no_duplicates([("port", 1), ("port", 2)])
    assert R._no_duplicates([("a", 1), ("b", 2)]) == {"a": 1, "b": 2}


def test_read_owner_only_closes_its_fd(tmp_path):
    path = write_owner(tmp_path / "receiver.json", "{}")
    before = _open_fds()
    for _ in range(5):
        assert R.read_owner_only(path, "config") == b"{}"
    assert _open_fds() == before


def test_valid_bind_refuses_an_integer_that_ip_address_would_read_as_loopback():
    assert R.valid_bind(2130706433) is False  # int form of 127.0.0.1


def test_valid_bind_refuses_multicast_and_reserved_even_if_the_allow_list_is_widened(monkeypatch):
    monkeypatch.setattr(D, "HOST_ONLY_CIDRS", ("127.0.0.0/8", "224.0.0.0/24", "240.0.0.0/24"))
    assert R.valid_bind("127.0.0.1") is True
    assert R.valid_bind("224.0.0.5") is False
    assert R.valid_bind("240.0.0.5") is False


def test_state_from_payload_refuses_a_seen_item_that_is_not_a_list():
    with pytest.raises(ValueError):
        R._state_from_payload({"e": "", "q": 0, "r": 0, "s": [(_digest("ab"), 1)]})
