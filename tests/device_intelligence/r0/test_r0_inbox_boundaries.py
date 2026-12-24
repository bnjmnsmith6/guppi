"""R0 inbox: a short os.read must not truncate what read_bytes returns (Wave 12).

Synthetic data only; offline.  os.read(fd, n) may return fewer than n bytes before end of file.  read_bytes issued one
os.read sized from fstat, so a short read returned a prefix of the file: read_rows then saw fewer rows (and possibly a
cut last line), and append_row / purge rewrote the inbox from that prefix, silently deleting accepted readings.
"""
from __future__ import annotations

import fcntl
import json
import os
import signal
import sys
from datetime import datetime, timedelta, timezone

import pytest

from guppi.r0 import inbox as I

NOW = datetime(2026, 11, 18, 20, 9, tzinfo=timezone.utc)
ROWS = [
    {"seq": n, "kind": "change", "state": "idle", "received_at": f"2026-11-18T20:0{n}:00.000000Z"}
    for n in range(1, 6)
]
OLD = {"seq": 0, "kind": "change", "state": "paused", "received_at": "2026-11-10T20:00:00.000000Z"}
NEW = {"seq": 9, "kind": "change", "state": "playing", "received_at": "2026-11-18T20:09:00.000000Z"}


def _owner(path, data: bytes):
    path.write_bytes(data)
    path.chmod(0o600)
    return path


def _serialized(rows) -> bytes:
    return "".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for r in rows).encode()


def _trial(tmp_path, rows=ROWS):
    trial = tmp_path / "trial"
    trial.mkdir()
    return trial, _owner(trial / "inbox.jsonl", _serialized(rows))


def _seqs(path):
    return [None if r is None else r["seq"] for r in I.read_rows(path)]


@pytest.fixture
def short_read(monkeypatch):
    """Make os.read return at most n bytes per call, as a real short read would."""
    real = os.read

    def install(n):
        calls = []

        def r(fd, size):
            calls.append(size)
            if len(calls) > 10000:
                raise AssertionError("os.read called too many times (loop not progressing)")
            return real(fd, min(size, n))

        monkeypatch.setattr(os, "read", r)
        return calls

    return install


@pytest.fixture
def deadline():
    def boom(*_):
        raise TimeoutError("read loop did not finish")

    previous = signal.signal(signal.SIGALRM, boom)
    signal.alarm(10)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


# --- short reads ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 7, 40])
def test_read_bytes_returns_the_whole_file_when_reads_are_short(tmp_path, short_read, deadline, n):
    _, path = _trial(tmp_path)
    short_read(n)
    assert I.read_bytes(path) == _serialized(ROWS)


@pytest.mark.parametrize("n", [1, 7, 40])
def test_read_rows_returns_every_row_when_reads_are_short(tmp_path, short_read, deadline, n):
    _, path = _trial(tmp_path)
    short_read(n)
    assert I.read_rows(path) == ROWS


@pytest.mark.parametrize("n", [1, 7, 40])
def test_read_bytes_through_a_held_folder_returns_the_whole_file_when_reads_are_short(tmp_path, short_read, deadline, n):
    trial, path = _trial(tmp_path)
    dfd = os.open(str(trial), os.O_RDONLY | os.O_DIRECTORY)
    try:
        short_read(n)
        assert I.read_bytes(path, dir_fd=dfd) == _serialized(ROWS)
        assert I.read_rows(path, dir_fd=dfd) == ROWS
    finally:
        os.close(dfd)


@pytest.mark.parametrize("max_bytes", [0, 3, 50, 10_000])
def test_read_bytes_max_bytes_still_returns_at_most_max_bytes_plus_one_under_short_reads(tmp_path, short_read,
                                                                                      deadline, max_bytes):
    path = _owner(tmp_path / "f.bin", b"0123456789" * 10)
    expected = (b"0123456789" * 10)[:max_bytes + 1]
    short_read(2)
    assert I.read_bytes(path, max_bytes=max_bytes) == expected


def test_read_bytes_max_bytes_on_a_short_file_returns_the_file(tmp_path, short_read, deadline):
    path = _owner(tmp_path / "f.bin", b"abcd")
    short_read(1)
    assert I.read_bytes(path, max_bytes=100) == b"abcd"
    assert I.read_bytes(_owner(tmp_path / "empty.bin", b"")) == b""


@pytest.mark.parametrize("n", [1, 7, 40])
def test_append_row_keeps_every_existing_row_when_reads_are_short(tmp_path, short_read, deadline, n):
    trial, path = _trial(tmp_path)
    short_read(n)
    I.append_row(path, NEW, trial / "erasures.log", NOW)
    short_read(10_000)
    assert _seqs(path) == [1, 2, 3, 4, 5, 9]
    assert not (trial / "erasures.log").exists()


@pytest.mark.parametrize("n", [1, 7, 40])
def test_append_row_through_a_held_folder_keeps_every_row_when_reads_are_short(tmp_path, short_read, deadline, n):
    trial, path = _trial(tmp_path)
    dfd = os.open(str(trial), os.O_RDONLY | os.O_DIRECTORY)
    try:
        short_read(n)
        I.append_row(path, NEW, trial / "erasures.log", NOW, dir_fd=dfd)
    finally:
        os.close(dfd)
    assert _seqs(path) == [1, 2, 3, 4, 5, 9]


def test_purge_under_short_reads_removes_only_expired_rows(tmp_path, short_read, deadline):
    trial, path = _trial(tmp_path, [OLD] + ROWS)
    short_read(7)
    record = I.purge(path, trial / "erasures.log", NOW)
    short_read(10_000)
    assert _seqs(path) == [1, 2, 3, 4, 5]
    assert record is not None and record["records_removed"] == 1


def test_list_accepted_under_short_reads_lists_every_row(tmp_path, short_read, deadline):
    _, path = _trial(tmp_path)
    short_read(7)
    assert [r["seq"] for r in I.list_accepted(path)] == [1, 2, 3, 4, 5]


def test_read_stops_at_end_of_file_when_a_read_returns_nothing(tmp_path, monkeypatch, deadline):
    """An empty os.read is end of file: return what was read so far, never spin."""
    _, path = _trial(tmp_path)
    real = os.read
    calls = []

    def r(fd, size):
        calls.append(size)
        if len(calls) == 1:
            return real(fd, min(size, 10))
        return b""

    monkeypatch.setattr(os, "read", r)
    assert I.read_bytes(path) == _serialized(ROWS)[:10]
    assert len(calls) == 2


def test_read_bytes_closes_its_descriptor_under_short_reads(tmp_path, short_read, deadline):
    _, path = _trial(tmp_path)

    def open_fds():
        return len(os.listdir("/proc/self/fd"))

    short_read(3)
    I.read_bytes(path)
    before = open_fds()
    for _ in range(5):
        I.read_bytes(path)
    assert open_fds() == before


def test_read_bytes_still_refuses_a_symlink_and_a_fifo_under_short_reads(tmp_path, short_read, deadline):
    target = _owner(tmp_path / "target", _serialized(ROWS))
    link = tmp_path / "link.jsonl"
    link.symlink_to(target)
    fifo = tmp_path / "fifo.jsonl"
    os.mkfifo(fifo, 0o600)
    short_read(1)
    for bad in (link, fifo):
        with pytest.raises(I.Refuse):
            I.read_bytes(bad)


# --- pins: behavior that must not change --------------------------------------------------------------------


def test_append_erase_holds_the_exclusive_lock_during_rollback(tmp_path, monkeypatch):
    """The rollback ftruncate must run while the exclusive flock is still held, or another writer that appended
    after the failure could lose its acknowledged record."""
    log = _owner(tmp_path / "erasures.log", b'{"bytes":1}\n')
    real_write, real_trunc = os.write, os.ftruncate
    writes, seen = [], []

    def w(fd, data):
        writes.append(1)
        if len(writes) == 1:
            return real_write(fd, bytes(memoryview(data)[:5]))
        raise OSError(5, "simulated I/O error")

    def trunc(fd, size):
        other = os.open(str(log), os.O_RDWR)
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            seen.append("unlocked")
            fcntl.flock(other, fcntl.LOCK_UN)
        except BlockingIOError:
            seen.append("locked")
        finally:
            os.close(other)
        return real_trunc(fd, size)

    monkeypatch.setattr(os, "write", w)
    monkeypatch.setattr(os, "ftruncate", trunc)
    with pytest.raises(I.Refuse):
        I.append_erase(log, now=NOW, files_removed=0, records_removed=1, nbytes=1)
    assert seen == ["locked"]
    assert log.read_bytes() == b'{"bytes":1}\n'


# Too deep for json.loads on every supported interpreter: CPython 3.12 and 3.13 parse nested arrays up to about
# 10,000 deep, while 3.11 stops near 1,000.
PARSER_DEEP = max(20000, 20 * sys.getrecursionlimit())


def test_malformed_lines_are_none_and_good_rows_survive(tmp_path):
    good = _serialized([ROWS[0]])
    data = (good + b"\xff\xfe\n\x00\n[1, 2]\n\"str\"\n" + b"[" * PARSER_DEEP + b"]" * PARSER_DEEP + b"\n"
            + b'{"seq": ' + b"9" * 5000 + b"}\n\n" + _serialized([ROWS[1]]))
    path = _owner(tmp_path / "inbox.jsonl", data)
    assert I.read_rows(path) == [ROWS[0], None, None, [1, 2], "str", None, None, ROWS[1]]


def test_purge_drops_malformed_and_expired_lines_and_counts_them(tmp_path):
    path = _owner(tmp_path / "inbox.jsonl", _serialized([OLD, ROWS[0]]) + b"not json\n" + _serialized([ROWS[1]]))
    record = I.purge(path, tmp_path / "erasures.log", NOW)
    assert _seqs(path) == [1, 2]
    assert record["records_removed"] == 2
    assert set(record) == {"ts", "kind", "files_removed", "records_removed", "bytes"}


def test_future_dated_beyond_ahead_max_is_dropped_and_retention_boundary_kept(tmp_path):
    from guppi.r0 import defaults as D

    ahead = dict(ROWS[0], received_at=I.fmt_utc(NOW + D.AHEAD_MAX + timedelta(seconds=1)))
    edge = dict(ROWS[1], received_at=I.fmt_utc(NOW - D.INBOX_RETENTION))
    path = _owner(tmp_path / "inbox.jsonl", _serialized([ahead, edge, ROWS[2]]))
    I.purge(path, tmp_path / "erasures.log", NOW)
    assert _seqs(path) == [2, 3]
