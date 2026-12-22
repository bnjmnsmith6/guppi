"""R0: a short os.write must not silently truncate the receiver counts line, the erase marker, the erase_failed line
or the HA sender's seq.json (Bedrock audit of main 6d926a43, ticket 2, remaining disjoint sites).

Synthetic data only; offline.  os.write(fd, data) may write fewer bytes than len(data) and return that count.
receiver.write_counts_line, erase._write_tombstone, erase._append_failure and ha.push._write_atomically ignored the
returned count, so a short write left a cut counts line, a cut erase marker, a cut erase_failed line, or replaced
seq.json with a truncated counter, with no error.
"""
from __future__ import annotations

import errno
import json
import os
import signal
from datetime import datetime, timezone

import pytest

from guppi.r0 import erase as E
from guppi.r0 import receiver as R
from guppi.r0.erase import EraseTrialFailed, erase_trial
from guppi.r0.ha import push
from guppi.r0.kill import request_stop
from r0_adapter_util import inbox_row, write_inbox
from r0_helpers import make_base
from r0_receiver_util import T0, make_trial, signed

UTC = timezone.utc


@pytest.fixture
def short_write(monkeypatch):
    """Make os.write accept at most n bytes per call, as a real short write would."""
    real = os.write

    def install(n):
        calls = []

        def w(fd, data):
            calls.append(len(data))
            if len(calls) > 10000:
                raise AssertionError("os.write called too many times (loop not progressing)")
            return real(fd, bytes(memoryview(data)[:n]))

        monkeypatch.setattr(os, "write", w)
        return calls

    return install


@pytest.fixture
def deadline():
    def boom(*_):
        raise TimeoutError("write loop did not finish")

    previous = signal.signal(signal.SIGALRM, boom)
    signal.alarm(10)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def _jsonl_ok(data: bytes) -> list[dict]:
    assert data == b"" or data.endswith(b"\n"), data
    return [json.loads(line) for line in data.splitlines()]


# --- receiver.write_counts_line (receiver.py) ---------------------------------------------------------------


@pytest.mark.parametrize("n", [7, 1])
def test_counts_line_completes_a_short_write(tmp_path, short_write, deadline, n):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        rec.handle(*signed(seq=1), received_at=T0)
        short_write(n)
        rec.write_counts_line(now=T0)
        rec.write_counts_line(now=T0)
    finally:
        rec.close()
    lines = _jsonl_ok(paths["log"].read_bytes())
    counts = [line for line in lines if line["kind"] == "counts"]
    assert len(counts) == 2
    assert counts[0]["accepted"] == 1


def test_counts_line_zero_byte_write_does_not_spin_or_add_a_partial_line(tmp_path, short_write, deadline):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        before = paths["log"].read_bytes() if paths["log"].exists() else b""
        short_write(0)
        rec.write_counts_line(now=T0)       # best effort: a failed counts line is skipped, never raised
    finally:
        rec.close()
    after = paths["log"].read_bytes() if paths["log"].exists() else b""
    assert after == before


# --- erase._write_tombstone (erase.py) ----------------------------------------------------------------------


def _killed_trial(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, [inbox_row("playing", T0)])
    (trial / "a.bin").write_bytes(b"x" * 8)
    request_stop(trial)
    return trial


@pytest.mark.parametrize("n", [7, 1])
def test_erase_marker_completes_a_short_write(tmp_path, short_write, deadline, n):
    trial = _killed_trial(tmp_path)
    short_write(n)
    erase_trial(trial, now=T0, erasures_log=tmp_path / "erasures.log")
    assert E.tombstone_path(trial).read_bytes() == b"erased 2026-11-18\n"


def test_erase_marker_zero_byte_write_raises_and_deletes_nothing(tmp_path, short_write, deadline):
    trial = _killed_trial(tmp_path)
    before = sorted(p.name for p in trial.iterdir())
    short_write(0)
    with pytest.raises(OSError, match="^short write returned 0 bytes$"):
        erase_trial(trial, now=T0, erasures_log=tmp_path / "erasures.log")
    assert trial.is_dir()
    assert sorted(p.name for p in trial.iterdir()) == before


# --- erase._append_failure (erase.py) -----------------------------------------------------------------------


def _fail_rmdir(monkeypatch):
    def busy(path, *a, **k):
        raise OSError(errno.EBUSY, "busy")

    monkeypatch.setattr(E.os, "rmdir", busy)


@pytest.mark.parametrize("n", [7, 1])
def test_erase_failed_line_completes_a_short_write(tmp_path, monkeypatch, short_write, deadline, n):
    trial = _killed_trial(tmp_path)
    _fail_rmdir(monkeypatch)
    log = tmp_path / "erasures.log"
    real_tombstone = E._write_tombstone

    def tombstone_then_short_writes(path, when):
        real_tombstone(path, when)      # the marker is written normally; only the later failure line is short
        short_write(n)

    monkeypatch.setattr(E, "_write_tombstone", tombstone_then_short_writes)
    with pytest.raises(EraseTrialFailed):
        erase_trial(trial, now=T0, erasures_log=log)
    lines = _jsonl_ok(log.read_bytes())
    assert lines[-1]["kind"] == "erase_failed"


def test_erase_failed_line_zero_byte_write_does_not_spin(tmp_path, short_write, deadline):
    log = tmp_path / "erasures.log"
    short_write(0)
    E._append_failure(log, T0, {"files": 2, "records": 1, "bytes": 8})   # best effort: swallowed, never raised
    assert not log.exists() or log.read_bytes() == b""


def test_append_failure_writes_the_whole_line_normally(tmp_path):
    log = tmp_path / "erasures.log"
    E._append_failure(log, T0, {"files": 2, "records": 1, "bytes": 8})
    assert _jsonl_ok(log.read_bytes()) == [
        {"ts": "2026-11-18", "kind": "erase_failed", "files_removed": 2, "records_removed": 1, "bytes": 8}]


# --- ha.push._write_atomically (ha/push.py) -----------------------------------------------------------------


@pytest.mark.parametrize("n", [7, 1])
def test_sender_seq_file_completes_a_short_write(tmp_path, short_write, deadline, n):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 4})
    short_write(n)
    assert push.next_seq(str(base)) == ("0123456789abcdef", 5)
    assert json.loads((base / "seq.json").read_text()) == {"epoch": "0123456789abcdef", "seq": 5}
    assert push.next_seq(str(base)) == ("0123456789abcdef", 6)


def test_sender_new_seq_file_completes_a_short_write(tmp_path, short_write, deadline):
    base = make_base(tmp_path)
    short_write(1)
    epoch, seq = push.next_seq(str(base))
    assert seq == 1
    assert json.loads((base / "seq.json").read_text()) == {"epoch": epoch, "seq": 1}


def test_sender_zero_byte_write_refuses_and_keeps_the_old_counter(tmp_path, short_write, deadline):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 4})
    before = (base / "seq.json").read_bytes()
    short_write(0)
    with pytest.raises(push.Refused) as info:
        push.next_seq(str(base))
    assert info.value.word == "seq"
    assert (base / "seq.json").read_bytes() == before
    assert not (base / "seq.json.tmp").exists()


# --- the helpers themselves ---------------------------------------------------------------------------------


@pytest.mark.parametrize("mod", [R, E, push], ids=["receiver", "erase", "push"])
def test_write_all_writes_everything_under_short_writes(tmp_path, short_write, deadline, mod):
    fd = os.open(str(tmp_path / "f"), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        short_write(3)
        assert mod._write_all(fd, b"abcdefghij") is None
    finally:
        os.close(fd)
    assert (tmp_path / "f").read_bytes() == b"abcdefghij"


@pytest.mark.parametrize("mod", [R, E, push], ids=["receiver", "erase", "push"])
def test_write_all_zero_raises_oserror(tmp_path, short_write, deadline, mod):
    fd = os.open(str(tmp_path / "f"), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        short_write(0)
        with pytest.raises(OSError, match="^short write returned 0 bytes$"):
            mod._write_all(fd, b"abc")
    finally:
        os.close(fd)


def test_normal_writes_are_unchanged(tmp_path):
    trial = _killed_trial(tmp_path)
    erase_trial(trial, now=T0, erasures_log=tmp_path / "erasures.log")
    assert E.tombstone_path(trial).read_bytes() == b"erased 2026-11-18\n"
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 4})
    assert push.next_seq(str(base)) == ("0123456789abcdef", 5)
    assert T0 == datetime(2026, 11, 18, 19, 30, tzinfo=UTC)


# --- failed partial appends are cut back (Bedrock F59-1 class) ----------------------------------------------


@pytest.fixture
def fail_after_partial(monkeypatch):
    """Make os.write store 20 bytes on the first call, then return 0 or raise OSError."""
    real = os.write

    def install(mode):
        calls = []

        def w(fd, data):
            calls.append(1)
            if len(calls) == 1:
                return real(fd, bytes(memoryview(data)[:20]))
            if mode == "zero":
                return 0
            raise OSError(5, "simulated I/O error")

        monkeypatch.setattr(os, "write", w)

    return install


@pytest.mark.parametrize("mode", ["zero", "oserror"])
def test_failed_partial_counts_line_is_cut_back_and_next_line_is_intact(tmp_path, monkeypatch, fail_after_partial,
                                                                       deadline, mode):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        rec.write_counts_line(now=T0)
        before = paths["log"].read_bytes()
        assert before.endswith(b"\n") and before
        fail_after_partial(mode)
        rec.write_counts_line(now=T0)          # best effort: skipped, never raised
        monkeypatch.undo()
        assert paths["log"].read_bytes() == before
        rec.write_counts_line(now=T0)
    finally:
        rec.close()
    lines = _jsonl_ok(paths["log"].read_bytes())
    assert [line["kind"] for line in lines].count("counts") == 2
    assert len(lines) == len(before.splitlines()) + 1


@pytest.mark.parametrize("mode", ["zero", "oserror"])
@pytest.mark.parametrize("prior", [False, True])
def test_failed_partial_erase_failed_line_is_cut_back_and_next_record_is_intact(tmp_path, monkeypatch,
                                                                               fail_after_partial, deadline,
                                                                               mode, prior):
    log = tmp_path / "erasures.log"
    if prior:
        E._append_failure(log, T0, {"files": 1, "records": 1, "bytes": 1})
    before = log.read_bytes() if log.exists() else b""
    fail_after_partial(mode)
    E._append_failure(log, T0, {"files": 2, "records": 1, "bytes": 8})
    monkeypatch.undo()
    assert (log.read_bytes() if log.exists() else b"") == before
    E._append_failure(log, T0, {"files": 3, "records": 1, "bytes": 9})
    lines = _jsonl_ok(log.read_bytes())
    assert [line["files_removed"] for line in lines] == ([1] if prior else []) + [3]


def test_failed_counts_line_still_returns_when_truncate_fails(tmp_path, monkeypatch, fail_after_partial, deadline):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        def bad_truncate(fd, size):
            raise OSError(1, "truncate refused")

        fail_after_partial("oserror")
        monkeypatch.setattr(os, "ftruncate", bad_truncate)
        rec.write_counts_line(now=T0)
    finally:
        rec.close()


def test_failed_erase_failed_line_still_returns_when_truncate_fails(tmp_path, monkeypatch, fail_after_partial,
                                                                    deadline):
    def bad_truncate(fd, size):
        raise OSError(1, "truncate refused")

    fail_after_partial("oserror")
    monkeypatch.setattr(os, "ftruncate", bad_truncate)
    E._append_failure(tmp_path / "erasures.log", T0, {"files": 2, "records": 1, "bytes": 8})


def test_counts_line_refused_by_the_file_check_leaves_the_log_unchanged(tmp_path):
    """A log the file check refuses (group-readable) is skipped before its size is recorded: nothing is cut."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        rec.write_counts_line(now=T0)
        before = paths["log"].read_bytes()
        assert before
        os.chmod(paths["log"], 0o640)
        rec.write_counts_line(now=T0)
        assert paths["log"].read_bytes() == before
    finally:
        rec.close()


def test_erase_failed_line_refused_by_the_file_check_leaves_the_log_unchanged(tmp_path):
    log = tmp_path / "erasures.log"
    E._append_failure(log, T0, {"files": 1, "records": 1, "bytes": 1})
    before = log.read_bytes()
    assert before
    os.chmod(log, 0o640)
    E._append_failure(log, T0, {"files": 2, "records": 1, "bytes": 8})
    assert log.read_bytes() == before



# --- shared-log locking and half-line separation (GUPPI Auditor finding on PR #59) -----------------------------

import fcntl
import threading


def _lock_is_held_by_someone_else(path) -> bool:
    """True if an exclusive flock on the file is currently held (flock is per open file description, so a separate
    open in this process conflicts with a lock the writer holds on its own fd)."""
    fd = os.open(str(path), os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _observing_write(monkeypatch, path, seen):
    real = os.write

    def w(fd, data):
        seen.append(_lock_is_held_by_someone_else(path))
        return real(fd, data)

    monkeypatch.setattr(os, "write", w)


def test_erase_failed_append_holds_an_exclusive_lock_while_writing(tmp_path, monkeypatch):
    log = tmp_path / "erasures.log"
    seen = []
    _observing_write(monkeypatch, log, seen)
    E._append_failure(log, T0, {"files": 1, "records": 1, "bytes": 1})
    assert seen and all(seen), seen
    assert not _lock_is_held_by_someone_else(log)


def test_counts_line_append_holds_an_exclusive_lock_while_writing(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        seen = []
        _observing_write(monkeypatch, paths["log"], seen)
        rec.write_counts_line(now=T0)
    finally:
        rec.close()
    assert seen and all(seen), seen


def test_erase_failed_append_waits_for_another_lock_holder(tmp_path, deadline):
    log = tmp_path / "erasures.log"
    E._append_failure(log, T0, {"files": 1, "records": 1, "bytes": 1})
    before = log.read_bytes()
    holder = os.open(str(log), os.O_RDWR)
    fcntl.flock(holder, fcntl.LOCK_EX)
    done = threading.Event()

    def worker():
        E._append_failure(log, T0, {"files": 2, "records": 1, "bytes": 2})
        done.set()

    t = threading.Thread(target=worker)
    t.start()
    try:
        assert not done.wait(0.5), "the append did not wait for the holder of the exclusive lock"
        assert log.read_bytes() == before
    finally:
        fcntl.flock(holder, fcntl.LOCK_UN)
        os.close(holder)
    t.join(10)
    assert done.is_set()
    assert [line["files_removed"] for line in _jsonl_ok(log.read_bytes())] == [1, 2]


def test_counts_line_waits_for_another_lock_holder(tmp_path, deadline):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        rec.write_counts_line(now=T0)
        before = paths["log"].read_bytes()
        holder = os.open(str(paths["log"]), os.O_RDWR)
        fcntl.flock(holder, fcntl.LOCK_EX)
        done = threading.Event()

        def worker():
            rec.write_counts_line(now=T0)
            done.set()

        t = threading.Thread(target=worker)
        t.start()
        try:
            assert not done.wait(0.5), "the counts line did not wait for the holder of the exclusive lock"
            assert paths["log"].read_bytes() == before
        finally:
            fcntl.flock(holder, fcntl.LOCK_UN)
            os.close(holder)
        t.join(10)
        assert done.is_set()
        assert len(_jsonl_ok(paths["log"].read_bytes())) == len(before.splitlines()) + 1
    finally:
        rec.close()


def test_erase_failed_line_after_a_half_line_starts_on_its_own_line(tmp_path):
    log = tmp_path / "erasures.log"
    log.write_bytes(b'{"bytes":1,"files_removed":1')        # a writer killed mid-line
    log.chmod(0o600)
    E._append_failure(log, T0, {"files": 2, "records": 1, "bytes": 8})
    lines = log.read_bytes().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[1])["files_removed"] == 2


def test_counts_line_after_a_half_line_starts_on_its_own_line(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        paths["log"].write_bytes(b'{"accepted":0,"dropped"')
        paths["log"].chmod(0o600)
        rec.write_counts_line(now=T0)
    finally:
        rec.close()
    lines = paths["log"].read_bytes().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[1])["kind"] == "counts"


def test_half_line_then_failed_append_rolls_back_only_its_own_bytes(tmp_path, fail_after_partial, monkeypatch,
                                                                   deadline):
    log = tmp_path / "erasures.log"
    log.write_bytes(b'{"half"')
    log.chmod(0o600)
    fail_after_partial("oserror")
    E._append_failure(log, T0, {"files": 2, "records": 1, "bytes": 8})
    monkeypatch.undo()
    assert log.read_bytes() == b'{"half"'



def _shared_lock_available(path) -> bool:
    fd = os.open(str(path), os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    finally:
        os.close(fd)


def test_erase_failed_append_lock_is_exclusive_not_shared(tmp_path, monkeypatch):
    log = tmp_path / "erasures.log"
    seen = []
    real = os.write

    def w(fd, data):
        seen.append(_shared_lock_available(log))
        return real(fd, data)

    monkeypatch.setattr(os, "write", w)
    E._append_failure(log, T0, {"files": 1, "records": 1, "bytes": 1})
    assert seen and not any(seen), seen


def test_counts_line_lock_is_exclusive_not_shared(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    seen = []
    real = os.write

    def w(fd, data):
        seen.append(_shared_lock_available(paths["log"]))
        return real(fd, data)

    try:
        monkeypatch.setattr(os, "write", w)
        rec.write_counts_line(now=T0)
    finally:
        rec.close()
    assert seen and not any(seen), seen


def test_one_byte_half_line_is_closed_off_too(tmp_path):
    log = tmp_path / "erasures.log"
    log.write_bytes(b"{")
    log.chmod(0o600)
    E._append_failure(log, T0, {"files": 2, "records": 1, "bytes": 8})
    lines = log.read_bytes().splitlines()
    assert lines[0] == b"{" and json.loads(lines[1])["files_removed"] == 2

    (tmp_path / "r").mkdir()
    paths = make_trial(tmp_path / "r")
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        paths["log"].write_bytes(b"{")
        paths["log"].chmod(0o600)
        rec.write_counts_line(now=T0)
    finally:
        rec.close()
    lines = paths["log"].read_bytes().splitlines()
    assert lines[0] == b"{" and json.loads(lines[1])["kind"] == "counts"
