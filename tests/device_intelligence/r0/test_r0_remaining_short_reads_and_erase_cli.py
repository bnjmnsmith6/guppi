"""R0: the last bare os.read sites must survive a short os.read, and erase-trial must not claim a line it did not write.

Synthetic data only; offline.  os.read(fd, n) may return fewer than n bytes before end of file.  receiver.read_owner_only,
ha.push.read_owner_only and the ha.push seq.json read each issued one os.read, so a short read returned a prefix of the
file: the receiver refused a good config/key/replay file, or (worse) accepted a file whose damaged tail the prefix cut
off; the sender refused a good key/config, or refused a good seq.json.  Separately, erase_trial always said "an
erase_failed line was written" even when _append_failure could not write it.
"""
from __future__ import annotations

import json
import os
import signal
from datetime import datetime, timezone
from pathlib import Path

import pytest

from guppi.r0 import erase as E
from guppi.r0 import kill as K
from guppi.r0 import receiver as R
from guppi.r0.ha import push as P

WHEN = datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)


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


def _owner_file(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    path.chmod(0o600)
    return path


BODY = b'{"entity_id": "media_player.tv", "padding": "0123456789abcdef"}'


# --- receiver.read_owner_only ---------------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 7, 40])
def test_receiver_read_owner_only_returns_the_whole_file_when_reads_are_short(tmp_path, short_read, deadline, n):
    p = _owner_file(tmp_path / "config.json", BODY)
    short_read(n)
    assert R.read_owner_only(p, "config") == BODY


@pytest.mark.parametrize("n", [1, 8, len(BODY)])
def test_receiver_read_owner_only_keeps_a_damaged_tail_when_reads_are_short(tmp_path, short_read, deadline, n):
    damaged = BODY + b"GARBAGE"
    p = _owner_file(tmp_path / "config.json", damaged)
    short_read(n)
    assert R.read_owner_only(p, "config") == damaged


def test_receiver_read_owner_only_refuses_a_file_that_grew_past_the_cap_after_fstat(tmp_path, monkeypatch):
    p = _owner_file(tmp_path / "config.json", b"{}")
    real_fstat = os.fstat

    def grow(fd):
        st = real_fstat(fd)
        with open(p, "ab") as fh:
            fh.write(b" " * (R.MAX_FILE + 1000))
        return st

    monkeypatch.setattr(R.os, "fstat", grow)
    with pytest.raises(R.RefuseToStart) as exc:
        R.read_owner_only(p, "config")
    assert exc.value.word == "config"


def test_receiver_read_owner_only_accepts_a_file_of_exactly_the_cap(tmp_path):
    data = b"x" * R.MAX_FILE
    p = _owner_file(tmp_path / "k", data)
    assert R.read_owner_only(p, "key") == data


def test_receiver_read_owner_only_returns_an_empty_file_as_empty(tmp_path, short_read, deadline):
    p = _owner_file(tmp_path / "empty", b"")
    short_read(1)
    assert R.read_owner_only(p, "config") == b""


# --- ha.push.read_owner_only ----------------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 7, 40])
def test_push_read_owner_only_returns_the_whole_file_when_reads_are_short(tmp_path, short_read, deadline, n):
    p = _owner_file(tmp_path / "config.json", BODY)
    short_read(n)
    assert P.read_owner_only(str(p), "config", P.EXIT_CONFIG) == BODY


@pytest.mark.parametrize("n", [1, 8, len(BODY)])
def test_push_read_owner_only_keeps_a_damaged_tail_when_reads_are_short(tmp_path, short_read, deadline, n):
    damaged = BODY + b"GARBAGE"
    p = _owner_file(tmp_path / "config.json", damaged)
    short_read(n)
    assert P.read_owner_only(str(p), "config", P.EXIT_CONFIG) == damaged


def test_push_load_key_reads_a_32_byte_key_when_reads_are_short(tmp_path, short_read, deadline):
    key = bytes(range(32))
    _owner_file(tmp_path / "r0.key", key)
    short_read(5)
    assert P.load_key(str(tmp_path)) == key


def test_push_read_owner_only_still_refuses_a_file_that_grew_past_the_cap_after_fstat(tmp_path, monkeypatch):
    p = _owner_file(tmp_path / "config.json", b"{}")
    real_fstat = os.fstat

    def grow(fd):
        st = real_fstat(fd)
        with open(p, "ab") as fh:
            fh.write(b" " * (P.MAX_FILE + 1000))
        return st

    monkeypatch.setattr(P.os, "fstat", grow)
    with pytest.raises(P.Refused) as exc:
        P.read_owner_only(str(p), "config", P.EXIT_CONFIG)
    assert exc.value.word == "config"


# --- ha.push seq.json -----------------------------------------------------------------------------------------


def _seq_dir(tmp_path, raw: bytes) -> Path:
    d = tmp_path / "seqdir"
    d.mkdir()
    _owner_file(d / "seq.json", raw)
    return d


SEQ = json.dumps({"epoch": "0123456789abcdef", "seq": 5}).encode()


@pytest.mark.parametrize("n", [1, 3, 20])
def test_push_next_seq_advances_a_good_counter_when_reads_are_short(tmp_path, short_read, deadline, n):
    d = _seq_dir(tmp_path, SEQ)
    short_read(n)
    assert P.next_seq(str(d)) == ("0123456789abcdef", 6)


def test_push_next_seq_still_refuses_a_damaged_counter_when_reads_are_short(tmp_path, short_read, deadline):
    d = _seq_dir(tmp_path, SEQ + b"GARBAGE")
    short_read(len(SEQ))
    with pytest.raises(P.Refused) as exc:
        P.next_seq(str(d))
    assert exc.value.word == "seq"
    assert (d / "seq.json").read_bytes() == SEQ + b"GARBAGE"


def test_push_next_seq_still_refuses_an_empty_counter(tmp_path, short_read, deadline):
    d = _seq_dir(tmp_path, b"")
    short_read(1)
    with pytest.raises(P.Refused):
        P.next_seq(str(d))


# --- erase._append_failure reporting --------------------------------------------------------------------------


def _killed_trial(tmp_path, name="trial"):
    trial = tmp_path / name
    trial.mkdir()
    (trial / "a.bin").write_bytes(b"12345678")
    K.request_stop(trial)
    return trial


def _fail_removal(monkeypatch):
    def busy(path, *a, **k):
        raise OSError(16, "busy")

    monkeypatch.setattr(E.os, "rmdir", busy)


def test_erase_failure_message_says_the_line_was_written_when_it_was(tmp_path, monkeypatch):
    trial = _killed_trial(tmp_path)
    log = tmp_path / "erasures.log"
    _fail_removal(monkeypatch)
    with pytest.raises(E.EraseTrialFailed) as exc:
        E.erase_trial(trial, now=WHEN, erasures_log=log)
    assert "an erase_failed line was written" in str(exc.value)
    assert "could NOT" not in str(exc.value)
    assert json.loads(log.read_text().splitlines()[-1])["kind"] == "erase_failed"
    assert E._append_failure(log, WHEN, {"files": 0, "records": 0, "bytes": 0}) is True


def test_erase_failure_message_says_so_when_the_log_cannot_be_opened(tmp_path, monkeypatch):
    trial = _killed_trial(tmp_path)
    log = tmp_path / "logdir"
    log.mkdir()                                   # the log path is a directory: open fails
    _fail_removal(monkeypatch)
    with pytest.raises(E.EraseTrialFailed) as exc:
        E.erase_trial(trial, now=WHEN, erasures_log=log)
    msg = str(exc.value)
    assert "the erase_failed line could NOT be written" in msg
    assert "an erase_failed line was written" not in msg
    assert "stopped part-way" in msg and "stop marker kept" in msg
    assert E.is_erased(trial)


def test_erase_failure_message_says_so_when_the_append_itself_fails(tmp_path, monkeypatch):
    trial = _killed_trial(tmp_path)
    log = tmp_path / "erasures.log"
    log.write_bytes(b'{"kind": "earlier"}\n')
    def busy(path, *a, **k):                       # removal fails, and from here on every write fails (no space)
        def no_space(fd, data):
            raise OSError(28, "no space")

        monkeypatch.setattr(E.os, "write", no_space)
        raise OSError(16, "busy")

    monkeypatch.setattr(E.os, "rmdir", busy)
    with pytest.raises(E.EraseTrialFailed) as exc:
        E.erase_trial(trial, now=WHEN, erasures_log=log)
    assert "the erase_failed line could NOT be written" in str(exc.value)
    assert log.read_bytes() == b'{"kind": "earlier"}\n'


def test_append_failure_returns_false_when_the_log_is_not_a_regular_file(tmp_path):
    fifo = tmp_path / "fifo.log"
    os.mkfifo(fifo, 0o600)
    assert E._append_failure(fifo, WHEN, {"files": 0, "records": 0, "bytes": 0}) is False


# --- pins added after mutation testing -------------------------------------------------------------------------


def _grow_after_fstat(monkeypatch, module, path: Path, extra: int):
    real_fstat = os.fstat
    target = os.stat(path).st_ino

    def grow(fd):
        st = real_fstat(fd)
        if st.st_ino != target:                   # e.g. the seq lock file: leave it alone
            return st
        with open(path, "ab") as fh:
            fh.write(b" " * extra)
        return st

    monkeypatch.setattr(module.os, "fstat", grow)


def test_push_next_seq_refuses_a_counter_that_grew_past_the_cap_after_fstat(tmp_path, monkeypatch):
    d = _seq_dir(tmp_path, SEQ)
    _grow_after_fstat(monkeypatch, P, d / "seq.json", P.MAX_FILE)
    with pytest.raises(P.Refused) as exc:
        P.next_seq(str(d))
    assert exc.value.word == "seq"


def test_push_read_owner_only_accepts_a_file_of_exactly_the_cap(tmp_path):
    data = b"x" * P.MAX_FILE
    p = _owner_file(tmp_path / "c", data)
    assert P.read_owner_only(str(p), "config", P.EXIT_CONFIG) == data


def test_push_next_seq_accepts_a_counter_of_exactly_the_cap(tmp_path):
    raw = SEQ + b" " * (P.MAX_FILE - len(SEQ))
    assert len(raw) == P.MAX_FILE
    d = _seq_dir(tmp_path, raw)
    assert P.next_seq(str(d)) == ("0123456789abcdef", 6)


def test_erase_failure_messages_are_exact(tmp_path, monkeypatch):
    trial = _killed_trial(tmp_path, "t1")
    _fail_removal(monkeypatch)
    with pytest.raises(E.EraseTrialFailed) as exc:
        E.erase_trial(trial, now=WHEN, erasures_log=tmp_path / "erasures.log")
    assert str(exc.value) == ("erase-trial stopped part-way after removing 2 entries; an erase_failed line was written "
                              "and the stop marker kept; run it again")
    trial2 = _killed_trial(tmp_path, "t2")
    log = tmp_path / "logdir2"
    log.mkdir()
    with pytest.raises(E.EraseTrialFailed) as exc:
        E.erase_trial(trial2, now=WHEN, erasures_log=log)
    assert str(exc.value) == ("erase-trial stopped part-way after removing 2 entries; the erase_failed line could NOT "
                              "be written and the stop marker kept; run it again")
