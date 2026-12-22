"""R0 adapter: the trial-ends.log ledger append must survive short, failed and concurrent writes.

Synthetic data only; offline.  The adapter's _append_ledger wrote the ledger line with one unchecked os.write on a
write-only descriptor, with no lock and no rollback: a short write silently stored a half line, a failed write left a
half line that fused with (and destroyed) the next recorded trial end, and a torn line left by a killed writer fused
with the next record.  The ledger exists so that deleting both trial-end files never extends retention, so a destroyed
ledger line weakens that check.

The DI-0 offline guard refuses subprocesses and fork, so "another process" is modelled by another thread with its own
open file description: flock locks belong to the open file description, so it contends exactly like a second process.
"""
from __future__ import annotations

import errno
import fcntl
import json
import os
import signal
import stat
import threading
from pathlib import Path

import pytest

from guppi.r0.adapter import Adapter


def _adapter(tmp_path, name="trial") -> Adapter:
    trial = tmp_path / name
    trial.mkdir(exist_ok=True)
    return Adapter(trial, erasures_log=tmp_path / "erasures.log")


def _ledger(tmp_path) -> Path:
    return tmp_path / "trial-ends.log"


def _line(adapter, day) -> bytes:
    return (json.dumps({"trial": adapter._ledger_key(), "trial_end": day},
                       sort_keys=True, separators=(",", ":")) + "\n").encode()


def _seed(tmp_path, data: bytes) -> Path:
    log = _ledger(tmp_path)
    log.write_bytes(data)
    log.chmod(0o600)
    return log


def _ends(log: Path):
    """Parsed trial_end of each line of this ledger, None for a line that is not a JSON object."""
    out = []
    for raw in log.read_bytes().splitlines():
        try:
            data = json.loads(raw)
        except ValueError:
            out.append(None)
            continue
        out.append(data.get("trial_end") if isinstance(data, dict) else None)
    return out


def _open_fds() -> int:
    return len(os.listdir("/proc/self/fd"))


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
def fail_after_partial(monkeypatch):
    """Make os.write store 20 bytes on the first call, then return 0 or raise OSError (ENOSPC or EIO)."""
    real = os.write

    def install(mode):
        calls = []

        def w(fd, data):
            calls.append(1)
            if len(calls) == 1:
                return real(fd, bytes(memoryview(data)[:20]))
            if mode == "zero":
                return 0
            if mode == "enospc":
                raise OSError(errno.ENOSPC, "simulated no space left on device")
            raise OSError(errno.EIO, "simulated I/O error")

        monkeypatch.setattr(os, "write", w)

    return install


# --------------------------------------------------------------------------- normal behaviour is unchanged


def test_normal_append_writes_one_line_owner_only(tmp_path):
    a = _adapter(tmp_path)
    a._append_ledger({"trial_end": "2026-12-02"})
    log = _ledger(tmp_path)
    assert log.read_bytes() == _line(a, "2026-12-02")
    assert stat.S_IMODE(log.stat().st_mode) == 0o600
    a._append_ledger({"trial_end": "2026-12-02"})  # already held: not appended again
    a._append_ledger({"trial_end": "2026-12-05"})  # later: not appended
    assert log.read_bytes() == _line(a, "2026-12-02")
    a._append_ledger({"trial_end": "2026-11-30"})  # earlier: appended
    assert log.read_bytes() == _line(a, "2026-12-02") + _line(a, "2026-11-30")


def test_symlinked_ledger_is_never_followed(tmp_path):
    a = _adapter(tmp_path)
    outside = tmp_path / "outside.log"
    outside.write_bytes(b"")
    _ledger(tmp_path).symlink_to(outside)
    a._append_ledger({"trial_end": "2026-12-02"})
    assert outside.read_bytes() == b""


def test_non_regular_ledger_is_refused_without_blocking(tmp_path, deadline):
    a = _adapter(tmp_path)
    os.mkfifo(_ledger(tmp_path), 0o600)
    before = _open_fds()
    a._append_ledger({"trial_end": "2026-12-02"})
    assert stat.S_ISFIFO(os.lstat(_ledger(tmp_path)).st_mode)
    assert _open_fds() == before


def test_group_readable_ledger_is_refused(tmp_path):
    a = _adapter(tmp_path)
    log = _seed(tmp_path, b"")
    log.chmod(0o640)
    a._append_ledger({"trial_end": "2026-12-02"})
    assert log.read_bytes() == b""


# --------------------------------------------------------------------------- short and zero-byte writes


@pytest.mark.parametrize("n", [7, 1])
def test_short_write_is_completed(tmp_path, short_write, deadline, n):
    a = _adapter(tmp_path)
    short_write(n)
    a._append_ledger({"trial_end": "2026-12-02"})
    assert _ledger(tmp_path).read_bytes() == _line(a, "2026-12-02")


@pytest.mark.parametrize("n", [7, 1])
def test_short_write_after_existing_records_keeps_every_line(tmp_path, short_write, deadline, n):
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    b._append_ledger({"trial_end": "2026-12-09"})
    before = _ledger(tmp_path).read_bytes()
    short_write(n)
    a._append_ledger({"trial_end": "2026-12-02"})
    assert _ledger(tmp_path).read_bytes() == before + _line(a, "2026-12-02")


def test_zero_byte_write_leaves_no_partial_line(tmp_path, monkeypatch, short_write, deadline):
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    b._append_ledger({"trial_end": "2026-12-09"})
    before = _ledger(tmp_path).read_bytes()
    short_write(0)
    a._append_ledger({"trial_end": "2026-12-02"})  # best effort: failure is swallowed, as before
    monkeypatch.undo()
    assert _ledger(tmp_path).read_bytes() == before
    a._append_ledger({"trial_end": "2026-12-02"})
    assert _ledger(tmp_path).read_bytes() == before + _line(a, "2026-12-02")
    assert None not in _ends(_ledger(tmp_path))


# --------------------------------------------------------------------------- failed write rolls back


@pytest.mark.parametrize("mode", ["zero", "enospc", "eio"])
@pytest.mark.parametrize("prior", [False, True])
def test_failed_append_is_cut_back_and_next_record_is_intact(tmp_path, monkeypatch, fail_after_partial, deadline,
                                                            mode, prior):
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    if prior:
        b._append_ledger({"trial_end": "2026-12-09"})
    log = _ledger(tmp_path)
    before = log.read_bytes() if log.exists() else b""
    fail_after_partial(mode)
    a._append_ledger({"trial_end": "2026-12-02"})
    monkeypatch.undo()
    assert (log.read_bytes() if log.exists() else b"") == before
    a._append_ledger({"trial_end": "2026-12-02"})
    assert log.read_bytes() == before + _line(a, "2026-12-02")
    assert None not in _ends(log)


def test_failed_fsync_is_cut_back(tmp_path, monkeypatch):
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    b._append_ledger({"trial_end": "2026-12-09"})
    log = _ledger(tmp_path)
    before = log.read_bytes()

    def bad_fsync(fd):
        raise OSError(errno.EIO, "simulated fsync failure")

    monkeypatch.setattr(os, "fsync", bad_fsync)
    a._append_ledger({"trial_end": "2026-12-02"})
    monkeypatch.undo()
    assert log.read_bytes() == before


def test_append_is_fsynced(tmp_path, monkeypatch):
    a = _adapter(tmp_path)
    synced = []
    real = os.fsync

    def spy(fd):
        synced.append(os.readlink(f"/proc/self/fd/{fd}"))
        return real(fd)

    monkeypatch.setattr(os, "fsync", spy)
    a._append_ledger({"trial_end": "2026-12-02"})
    assert str(_ledger(tmp_path)) in synced


def test_failed_truncate_is_swallowed_and_fd_is_not_leaked(tmp_path, monkeypatch, fail_after_partial, deadline):
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    b._append_ledger({"trial_end": "2026-12-09"})
    truncated = []

    def bad_truncate(fd, size):
        truncated.append(size)
        raise OSError(errno.EPERM, "truncate refused")

    fail_after_partial("enospc")
    monkeypatch.setattr(os, "ftruncate", bad_truncate)
    before = _open_fds()
    for _ in range(5):
        assert a._append_ledger({"trial_end": "2026-12-02"}) is None
    assert _open_fds() == before
    assert truncated, "rollback did not try to cut the partial line back"


def test_failure_before_the_size_is_known_truncates_nothing(tmp_path, monkeypatch):
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    b._append_ledger({"trial_end": "2026-12-09"})
    log = _ledger(tmp_path)
    before = log.read_bytes()
    truncated = []
    real_trunc = os.ftruncate

    def spy_trunc(fd, size):
        truncated.append(size)
        return real_trunc(fd, size)

    def refuse(fd, op):
        raise OSError(errno.EIO, "simulated lock failure")

    monkeypatch.setattr(os, "ftruncate", spy_trunc)
    monkeypatch.setattr(fcntl, "flock", refuse)  # fails after open, before the size is read
    a._append_ledger({"trial_end": "2026-12-02"})
    monkeypatch.undo()
    assert truncated == []
    assert log.read_bytes() == before


def test_failed_append_closes_its_descriptor(tmp_path, monkeypatch, fail_after_partial, deadline):
    a = _adapter(tmp_path)
    fail_after_partial("eio")
    before = _open_fds()
    for _ in range(5):
        a._append_ledger({"trial_end": "2026-12-02"})
    assert _open_fds() == before


# --------------------------------------------------------------------------- torn line left by a killed writer


def test_torn_line_from_a_killed_writer_does_not_fuse_with_the_next_record(tmp_path):
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    b._append_ledger({"trial_end": "2026-12-09"})
    log = _ledger(tmp_path)
    with open(log, "ab") as f:
        f.write(b'{"trial":"/x/trial","trial_e')  # SIGKILL mid-write: half a line, no newline
    a._append_ledger({"trial_end": "2026-12-02"})
    assert _ends(log) == ["2026-12-09", None, "2026-12-02"]
    assert log.read_bytes().endswith(b"\n")
    assert a._read_ledger() == {"trial_end": "2026-12-02"}


def test_one_byte_torn_line_is_also_separated(tmp_path):
    a = _adapter(tmp_path)
    log = _seed(tmp_path, b"{")
    a._append_ledger({"trial_end": "2026-12-02"})
    assert _ends(log) == [None, "2026-12-02"]


def test_ledger_ending_in_newline_gets_no_extra_blank_line(tmp_path):
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    b._append_ledger({"trial_end": "2026-12-09"})
    a._append_ledger({"trial_end": "2026-12-02"})
    assert b"\n\n" not in _ledger(tmp_path).read_bytes()


def test_empty_ledger_gets_no_leading_newline(tmp_path):
    a = _adapter(tmp_path)
    _seed(tmp_path, b"")
    a._append_ledger({"trial_end": "2026-12-02"})
    assert _ledger(tmp_path).read_bytes() == _line(a, "2026-12-02")


# --------------------------------------------------------------------------- locking


def _lock_state(log: Path) -> str:
    other = os.open(str(log), os.O_RDWR)
    try:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(other, fcntl.LOCK_UN)
        return "unlocked"
    except BlockingIOError:
        return "locked"
    finally:
        os.close(other)


def test_ledger_append_holds_an_exclusive_lock_while_writing(tmp_path, monkeypatch):
    a = _adapter(tmp_path)
    seen = []
    real = os.write

    def w(fd, data):
        seen.append(_lock_state(_ledger(tmp_path)))
        return real(fd, data)

    monkeypatch.setattr(os, "write", w)
    a._append_ledger({"trial_end": "2026-12-02"})
    assert seen and set(seen) == {"locked"}


def test_ledger_append_opens_the_ledger_read_write_without_following_links(tmp_path, monkeypatch):
    a = _adapter(tmp_path)
    flags = []
    real = os.open

    def spy(path, fl, *args, **kw):
        if str(path) == str(_ledger(tmp_path)):
            flags.append(fl)
        return real(path, fl, *args, **kw)

    monkeypatch.setattr(os, "open", spy)
    a._append_ledger({"trial_end": "2026-12-02"})
    flags = [fl for fl in flags if fl & os.O_APPEND]  # _read_ledger opens the ledger read-only first
    assert len(flags) == 1
    fl = flags[0]
    assert fl & os.O_ACCMODE == os.O_RDWR
    for need in (os.O_CREAT, os.O_APPEND, os.O_NOFOLLOW, os.O_NONBLOCK):
        assert fl & need == need


def _failing_writer_with_interleaved_second_writer(tmp_path, monkeypatch, when):
    """Writer A fails after a partial write; writer B appends at point WHEN of A's append.

    WHEN == "fstat": B is inserted right after A's first ledger fstat; if A does not hold the lock yet B runs at
    once, otherwise it waits for A's lock in another thread.  WHEN == "write": B is inserted during A's first
    os.write.  Returns the ledger path, B's line and the seeding adapter.
    """
    a = _adapter(tmp_path)
    b = _adapter(tmp_path, "other")
    seed = _adapter(tmp_path, "seed")
    seed._append_ledger({"trial_end": "2026-12-09"})
    log = _ledger(tmp_path)
    real_fstat, real_write, real_flock, real_open = os.fstat, os.write, fcntl.flock, os.open
    state = {"a_fds": set(), "locked": set(), "inserted": False, "thread": None, "b_done": threading.Event()}
    main = threading.main_thread()

    def spy_open(path, fl, *args, **kw):
        fd = real_open(path, fl, *args, **kw)
        if str(path) == str(log) and fl & os.O_APPEND and threading.current_thread() is main and not state["a_fds"]:
            # Writer A's append descriptor only: _read_ledger opens the ledger read-only first, and on the unfixed
            # code writer B runs synchronously on the main thread and opens the ledger with O_APPEND too.
            state["a_fds"].add(fd)
        return fd

    def spy_flock(fd, op):
        r = real_flock(fd, op)
        if fd in state["a_fds"] and op & fcntl.LOCK_EX:
            state["locked"].add(fd)
        return r

    def run_b():
        try:
            b._append_ledger({"trial_end": "2026-12-20"})
        finally:
            state["b_done"].set()

    def insert_b():
        state["inserted"] = True
        if state["a_fds"] & state["locked"]:
            t = threading.Thread(target=run_b, daemon=True)
            state["thread"] = t
            t.start()
            state["b_done"].wait(1.0)  # blocked on A's lock if A holds it; finished if A does not
        else:
            run_b()

    def spy_fstat(fd):
        st = real_fstat(fd)
        if when == "fstat" and fd in state["a_fds"] and not state["inserted"]:
            insert_b()
        return st

    calls = []

    def w(fd, data):
        if fd not in state["a_fds"]:
            return real_write(fd, data)
        calls.append(1)
        if len(calls) == 1:
            if when == "write" and not state["inserted"]:
                insert_b()
            return real_write(fd, bytes(memoryview(data)[:20]))
        return 0

    monkeypatch.setattr(os, "open", spy_open)
    monkeypatch.setattr(fcntl, "flock", spy_flock)
    monkeypatch.setattr(os, "fstat", spy_fstat)
    monkeypatch.setattr(os, "write", w)
    try:
        a._append_ledger({"trial_end": "2026-12-02"})
    finally:
        monkeypatch.undo()
    assert state["inserted"], "writer B was never interleaved"
    if state["thread"] is not None:
        state["thread"].join(30)
        assert not state["thread"].is_alive()
    return log, _line(b, "2026-12-20"), seed


def test_rollback_keeps_a_record_another_writer_appended_between_size_read_and_lock(tmp_path, monkeypatch, deadline):
    """GUPPI Auditor follow-up on #59: the size must be read strictly inside the lock."""
    log, b_line, seed = _failing_writer_with_interleaved_second_writer(tmp_path, monkeypatch, "fstat")
    data = log.read_bytes()
    assert b_line in data, "writer B's acknowledged record was deleted by writer A's rollback"
    assert data == _line(seed, "2026-12-09") + b_line
    assert None not in _ends(log)


def test_rollback_never_deletes_another_writers_acknowledged_record(tmp_path, monkeypatch, deadline):
    log, b_line, seed = _failing_writer_with_interleaved_second_writer(tmp_path, monkeypatch, "write")
    data = log.read_bytes()
    assert b_line in data
    assert data == _line(seed, "2026-12-09") + b_line
    assert None not in _ends(log)


def test_concurrent_ledger_writers_never_fuse_or_lose_lines(tmp_path):
    """Several writers (separate open file descriptions, as separate processes have) append at once."""
    writers = [_adapter(tmp_path, f"trial{i}") for i in range(6)]
    rounds = 25
    barrier = threading.Barrier(len(writers))
    errors = []

    def run(ad):
        try:
            barrier.wait(10)
            for r in range(rounds):
                ad._append_ledger({"trial_end": f"2026-12-{28 - r:02d}"})  # strictly earlier: every round appends
        except BaseException as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(ad,)) for ad in writers]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not errors
    log = _ledger(tmp_path)
    data = log.read_bytes()
    assert data.endswith(b"\n")
    parsed = [json.loads(x) for x in data.splitlines()]  # a fused or torn line raises here
    assert len(parsed) == len(writers) * rounds
    for ad in writers:
        mine = sorted(p["trial_end"] for p in parsed if p["trial"] == ad._ledger_key())
        assert mine == sorted(f"2026-12-{28 - r:02d}" for r in range(rounds))


def test_close_error_after_a_good_append_is_swallowed(tmp_path, monkeypatch):
    """The ledger append is best effort: an error reported by close must not escape, as before the fix."""
    a = _adapter(tmp_path)
    log = _ledger(tmp_path)
    real_open, real_close = os.open, os.close
    ours = set()

    def spy_open(path, fl, *args, **kw):
        fd = real_open(path, fl, *args, **kw)
        if str(path) == str(log) and fl & os.O_APPEND:
            ours.add(fd)
        return fd

    def close_then_fail(fd):
        mine = fd in ours
        real_close(fd)
        if mine:
            raise OSError(errno.EIO, "simulated close failure")

    monkeypatch.setattr(os, "open", spy_open)
    monkeypatch.setattr(os, "close", close_then_fail)
    assert a._append_ledger({"trial_end": "2026-12-02"}) is None
    monkeypatch.undo()
    assert ours
    assert log.read_bytes() == _line(a, "2026-12-02")
