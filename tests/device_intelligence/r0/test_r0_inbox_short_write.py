"""R0 inbox: a short os.write must not silently truncate the inbox or the erasures log (GUPPI Auditor finding).

Synthetic data only; offline.  os.write(fd, data) may write fewer bytes than len(data) and return that count.
_atomic_write (used by write_rows, append_row and purge) and append_erase ignored the returned count, so a short
write replaced the inbox with a truncated file (2 rows -> an unreadable fragment) or cut an erase record, with no error.
"""
from __future__ import annotations

import json
import os
import signal
from datetime import datetime, timezone

import pytest

from guppi.r0 import inbox as I

NOW = datetime(2026, 11, 18, 20, 9, tzinfo=timezone.utc)
ROWS = [
    {"seq": 1, "kind": "change", "state": "idle", "received_at": "2026-11-18T20:04:00.000000Z"},
    {"seq": 2, "kind": "change", "state": "playing", "received_at": "2026-11-18T20:09:00.000000Z"},
]
OLD = {"seq": 0, "kind": "change", "state": "paused", "received_at": "2026-11-10T20:00:00.000000Z"}


def _owner(path, data: bytes):
    path.write_bytes(data)
    path.chmod(0o600)
    return path


def _serialized(rows) -> bytes:
    return "".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for r in rows).encode()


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


def _inbox(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    return _owner(trial / "inbox.jsonl", _serialized([OLD]))


@pytest.mark.parametrize("n", [7, 1])
def test_write_rows_completes_a_short_write(tmp_path, short_write, deadline, n):
    path = _inbox(tmp_path)
    short_write(n)
    I.write_rows(path, ROWS)
    assert path.read_bytes() == _serialized(ROWS)
    assert I.read_rows(path) == ROWS


@pytest.mark.parametrize("n", [7, 1])
def test_append_row_completes_a_short_write(tmp_path, short_write, deadline, n):
    path = _inbox(tmp_path)
    _owner(path, _serialized(ROWS[:1]))
    short_write(n)
    I.append_row(path, ROWS[1], tmp_path / "erasures.log", NOW)
    assert I.read_rows(path) == ROWS


@pytest.mark.parametrize("n", [7, 1])
def test_purge_rewrite_completes_a_short_write(tmp_path, short_write, deadline, n):
    path = _inbox(tmp_path)
    _owner(path, _serialized([OLD] + ROWS))
    short_write(n)
    erased = I.purge(path, tmp_path / "erasures.log", NOW)
    assert erased is not None and erased["records_removed"] == 1
    assert path.read_bytes() == _serialized(ROWS)


@pytest.mark.parametrize("n", [7, 1])
def test_append_erase_completes_a_short_write(tmp_path, short_write, deadline, n):
    log = tmp_path / "erasures.log"
    short_write(n)
    rec = I.append_erase(log, now=NOW, files_removed=1, records_removed=2, nbytes=99)
    I.append_erase(log, now=NOW, files_removed=0, records_removed=1, nbytes=5)
    lines = log.read_bytes().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0]) == rec
    assert json.loads(lines[1])["bytes"] == 5


@pytest.mark.parametrize("n", [7, 1])
def test_dir_fd_write_completes_a_short_write(tmp_path, short_write, deadline, n):
    path = _inbox(tmp_path)
    dir_fd = os.open(str(path.parent), os.O_RDONLY | os.O_DIRECTORY)
    try:
        short_write(n)
        I.write_rows(path, ROWS, dir_fd=dir_fd)
    finally:
        os.close(dir_fd)
    assert path.read_bytes() == _serialized(ROWS)


def test_write_rows_zero_byte_write_raises_and_keeps_the_old_inbox(tmp_path, short_write, deadline):
    path = _inbox(tmp_path)
    before = path.read_bytes()
    short_write(0)
    with pytest.raises(I.Refuse) as info:
        I.write_rows(path, ROWS)
    assert isinstance(info.value.__cause__, OSError)
    assert "short write returned 0 bytes" in str(info.value.__cause__)
    assert path.read_bytes() == before
    assert sorted(p.name for p in path.parent.iterdir()) == ["inbox.jsonl"]


def test_append_erase_zero_byte_write_raises(tmp_path, short_write, deadline):
    log = tmp_path / "erasures.log"
    short_write(0)
    with pytest.raises(I.Refuse) as info:
        I.append_erase(log, now=NOW, files_removed=1, records_removed=1, nbytes=1)
    assert isinstance(info.value.__cause__, OSError)
    assert "short write returned 0 bytes" in str(info.value.__cause__)


def test_write_all_writes_everything_under_short_writes(tmp_path, short_write, deadline):
    path = tmp_path / "f"
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        short_write(3)
        assert I._write_all(fd, b"abcdefghij") is None
    finally:
        os.close(fd)
    assert path.read_bytes() == b"abcdefghij"


def test_write_all_zero_raises_oserror(tmp_path, short_write, deadline):
    fd = os.open(str(tmp_path / "f"), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        short_write(0)
        with pytest.raises(OSError, match="^short write returned 0 bytes$"):
            I._write_all(fd, b"abc")
    finally:
        os.close(fd)


def test_normal_writes_are_unchanged(tmp_path):
    path = _inbox(tmp_path)
    I.write_rows(path, ROWS)
    assert path.read_bytes() == _serialized(ROWS)
    assert path.stat().st_mode & 0o777 == 0o600
    I.write_rows(path, [])
    assert not path.exists()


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


def _erase(log, n):
    return I.append_erase(log, now=NOW, files_removed=1, records_removed=n, nbytes=n)


@pytest.mark.parametrize("mode", ["zero", "oserror"])
@pytest.mark.parametrize("prior_records", [0, 2])
def test_failed_append_erase_is_cut_back_and_next_record_is_intact(tmp_path, monkeypatch, fail_after_partial,
                                                                  deadline, mode, prior_records):
    """Bedrock F59-1: a failed append_erase left a half line that fused with (and destroyed) the next record."""
    log = tmp_path / "erasures.log"
    for n in range(prior_records):
        _erase(log, n + 1)
    before = log.read_bytes() if log.exists() else b""
    fail_after_partial(mode)
    with pytest.raises(I.Refuse):
        _erase(log, 9)
    monkeypatch.undo()
    after_failure = log.read_bytes() if log.exists() else b""
    assert after_failure == before
    _erase(log, 7)
    rows = I.read_rows(log)
    assert None not in rows
    assert [r["records_removed"] for r in rows] == list(range(1, prior_records + 1)) + [7]
    assert log.read_bytes().endswith(b"\n")


def test_failed_append_erase_still_refuses_when_truncate_fails(tmp_path, monkeypatch, fail_after_partial, deadline):
    log = tmp_path / "erasures.log"
    _erase(log, 1)

    def bad_truncate(fd, size):
        raise OSError(1, "truncate refused")

    fail_after_partial("oserror")
    monkeypatch.setattr(os, "ftruncate", bad_truncate)
    with pytest.raises(I.Refuse) as info:
        _erase(log, 9)
    assert isinstance(info.value.__cause__, OSError) and info.value.__cause__.errno == 5


def test_oserror_before_size_is_recorded_still_refuses_write_fail(tmp_path, monkeypatch):
    """If the failure happens before prior_size is known, nothing is truncated and the refusal is unchanged."""
    import errno

    def full(*_a, **_k):
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(I, "_check_reg", full)
    with pytest.raises(I.Refuse) as raised:
        _erase(tmp_path / "erasures.log", 1)
    assert raised.value.word == "WRITE_FAIL"


def _records(log):
    return I.read_rows(log)


def test_rollback_never_deletes_another_writers_acknowledged_record(tmp_path, monkeypatch, deadline):
    """GUPPI Auditor: writer 1 fails after a partial write while writer 2 (another open file) appends.

    flock locks belong to the open file description, so a second open in this process contends like a second
    process (the DI-0 offline guard refuses subprocesses).
    """
    import threading

    log = tmp_path / "erasures.log"
    _erase(log, 1)
    before = log.read_bytes()
    started, done = threading.Event(), threading.Event()
    errors = []

    def writer2():
        started.set()
        try:
            _erase(log, 42)
        except BaseException as exc:  # reported by the assertions below
            errors.append(exc)
        done.set()

    real = os.write
    calls = []
    threads = []
    state = {"done_before_failure": None}

    def w(fd, data):
        calls.append(1)
        if len(calls) == 1:
            return real(fd, bytes(memoryview(data)[:20]))
        t = threading.Thread(target=writer2, daemon=True)
        threads.append(t)
        t.start()
        assert started.wait(10)
        # Without a lock, writer 2 finishes here; with the lock, it waits for writer 1 to close.
        state["done_before_failure"] = done.wait(2)
        return 0

    monkeypatch.setattr(os, "write", w)
    with pytest.raises(I.Refuse):
        _erase(log, 9)
    monkeypatch.undo()
    assert threads, "second writer was not started"
    threads[0].join(30)
    assert not threads[0].is_alive() and not errors
    rows = _records(log)
    assert log.read_bytes().startswith(before)
    assert None not in rows
    assert sorted(r["records_removed"] for r in rows) == [1, 42]


def test_append_erase_holds_an_exclusive_lock_while_writing(tmp_path, monkeypatch):
    import fcntl

    log = tmp_path / "erasures.log"
    seen = []
    real = os.write

    def w(fd, data):
        other = os.open(str(log), os.O_RDWR)
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            seen.append("unlocked")
            fcntl.flock(other, fcntl.LOCK_UN)
        except BlockingIOError:
            seen.append("locked")
        finally:
            os.close(other)
        return real(fd, data)

    monkeypatch.setattr(os, "write", w)
    _erase(log, 1)
    assert seen and set(seen) == {"locked"}


def test_erase_failure_writer_takes_the_same_lock(tmp_path, monkeypatch):
    import fcntl
    from guppi.r0 import erase as E

    log = tmp_path / "erasures.log"
    seen = []
    real = os.write

    def w(fd, data):
        other = os.open(str(log), os.O_RDWR)
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            seen.append("unlocked")
            fcntl.flock(other, fcntl.LOCK_UN)
        except BlockingIOError:
            seen.append("locked")
        finally:
            os.close(other)
        return real(fd, data)

    monkeypatch.setattr(os, "write", w)
    E._append_failure(log, NOW, {"files": 1, "records": 1, "bytes": 1})
    assert seen == ["locked"]


def test_partial_line_left_by_a_killed_writer_does_not_fuse_with_the_next_record(tmp_path):
    log = tmp_path / "erasures.log"
    _erase(log, 1)
    with open(log, "ab") as f:
        f.write(b'{"bytes":9,"files_r')  # SIGKILL mid-write: half a line, no newline
    _erase(log, 3)
    rows = _records(log)
    assert [None if r is None else r["records_removed"] for r in rows] == [1, None, 3]
    assert log.read_bytes().endswith(b"\n")
    _erase(log, 4)
    rows = _records(log)
    assert [None if r is None else r["records_removed"] for r in rows] == [1, None, 3, 4]


def test_log_ending_in_newline_gets_no_extra_blank_line(tmp_path):
    log = tmp_path / "erasures.log"
    _erase(log, 1)
    _erase(log, 2)
    assert b"\n\n" not in log.read_bytes()
    assert len(log.read_bytes().splitlines()) == 2


def test_one_byte_partial_line_is_also_separated(tmp_path):
    log = tmp_path / "erasures.log"
    log.write_bytes(b"{")
    log.chmod(0o600)
    _erase(log, 3)
    rows = _records(log)
    assert [None if r is None else r["records_removed"] for r in rows] == [None, 3]
