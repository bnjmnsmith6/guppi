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
