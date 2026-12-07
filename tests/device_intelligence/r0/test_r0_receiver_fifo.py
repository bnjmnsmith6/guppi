"""R0-PR2: a FIFO at a receiver path must be refused at once, not block (same class of bug as Bedrock PR1 re-check 2).

Written before the opens grew O_NONBLOCK.
"""
from __future__ import annotations

import ast
import os
import threading
import time
from datetime import timedelta
from pathlib import Path

from r0_receiver_util import T0, Clock, make_trial, signed
from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import kill as K
from guppi.r0 import receiver as R


def _with_fifo(path: Path, *, peer: str, fn):
    """Replace `path` with a FIFO, run `fn`, and unblock a peer after 1 s so a blocking open fails the elapsed bound instead of hanging."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    os.mkfifo(path, 0o600)
    flag = peer  # "writer" unblocks a blocking read-open; "reader" unblocks a blocking write-open

    def open_peer():
        time.sleep(1.0)
        try:
            mode = os.O_WRONLY if flag == "writer" else os.O_RDONLY
            os.close(os.open(str(path), mode))
        except OSError:
            pass

    thread = threading.Thread(target=open_peer, daemon=True)
    thread.start()
    start = time.monotonic()
    try:
        result = fn()
    except Exception as exc:
        result = exc
    elapsed = time.monotonic() - start
    try:
        release = os.open(str(path), os.O_RDWR | os.O_NONBLOCK)
        os.close(release)
    except OSError:
        pass
    thread.join(5)
    return result, elapsed


def test_fifo_key_is_refused_without_blocking(tmp_path):
    paths = make_trial(tmp_path)
    result, elapsed = _with_fifo(paths["key_path"], peer="writer",
                                 fn=lambda: R.Receiver.from_config(paths["cfg_path"], now=T0))
    assert isinstance(result, R.RefuseToStart) and result.word == "key"
    assert elapsed < 0.5, elapsed


def test_fifo_config_is_refused_without_blocking(tmp_path):
    paths = make_trial(tmp_path)
    result, elapsed = _with_fifo(paths["cfg_path"], peer="writer",
                                 fn=lambda: R.Receiver.from_config(paths["cfg_path"], now=T0))
    assert isinstance(result, R.RefuseToStart) and result.word == "config"
    assert elapsed < 0.5, elapsed


def test_fifo_replay_is_refused_without_blocking(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    replay = paths["trial"] / "replay.json"
    assert replay.is_file()
    result, elapsed = _with_fifo(replay, peer="writer",
                                 fn=lambda: R.Receiver.from_config(paths["cfg_path"], now=T0))
    assert isinstance(result, R.RefuseToStart) and result.word == "replay"
    assert elapsed < 0.5, elapsed


def test_fifo_inbox_is_refused_without_blocking(tmp_path):
    paths = make_trial(tmp_path)
    result, elapsed = _with_fifo(paths["inbox"], peer="writer",
                                 fn=lambda: R.Receiver.from_config(paths["cfg_path"], now=T0))
    assert isinstance(result, R.RefuseToStart) and result.word == "inbox"
    assert elapsed < 0.5, elapsed


def test_fifo_erasures_log_is_refused_without_blocking(tmp_path):
    """A FIFO at the erase log must not block a purge that would append an erase record."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.clock = Clock(T0 + D.INBOX_RETENTION + timedelta(seconds=1))

    def purge():
        rec.purge()

    result, elapsed = _with_fifo(paths["erasures"], peer="reader", fn=purge)
    assert elapsed < 0.5, elapsed
    assert isinstance(result, (R.RefuseToStart, I.Refuse, OSError))
    if isinstance(result, R.RefuseToStart) or isinstance(result, I.Refuse):
        assert result.word in {"inbox", "log", "erase"}


def test_fifo_at_the_atomic_tmp_path_is_refused_without_blocking(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    tmp = paths["trial"] / "replay.json.tmp"
    result, elapsed = _with_fifo(tmp, peer="reader",
                                 fn=lambda: rec.handle(*signed(seq=1), received_at=T0))
    assert elapsed < 0.5, elapsed
    # Unique O_EXCL tmp names mean a leftover FIFO at the fixed *.tmp name is not on the write path.
    # The handle must still accept and persist, and must not block on the leftover.
    assert isinstance(result, R.HandleResult) and result.accepted
    assert rec.inbox_count() == 1


def test_fifo_kill_is_detected_without_opening(tmp_path):
    """is_killed uses lstat only, so a FIFO KILL still means stop and must not block."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    kill_path = paths["trial"] / "KILL"
    result, elapsed = _with_fifo(kill_path, peer="writer",
                                 fn=lambda: (K.is_killed(paths["trial"]), rec.handle(*signed(), received_at=T0)))
    assert elapsed < 0.5, elapsed
    killed, handled = result
    assert killed is True
    assert handled.reason == "KILLED"
    assert rec.inbox_count() == 0


def test_receiver_and_inbox_opens_are_non_blocking():
    roots = [
        Path(__file__).resolve().parents[3] / "src/guppi/r0/receiver.py",
        Path(__file__).resolve().parents[3] / "src/guppi/r0/inbox.py",
        Path(__file__).resolve().parents[3] / "src/guppi/r0/kill.py",
    ]
    opens = []
    for path in roots:
        tree = ast.parse(path.read_text())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and ast.unparse(n.func) == "os.open":
                flags = ast.unparse(n.args[1])
                if "O_DIRECTORY" in flags:
                    continue
                if path.name == "inbox.py" and flags == "flags":
                    continue   # fix4: inside inbox._open_at; its call sites are checked below
                opens.append((path.name, flags))
            if isinstance(n, ast.Call) and ast.unparse(n.func) in ("_open_at", "I._open_at"):
                opens.append((path.name, ast.unparse(n.args[1])))
    assert opens, "expected os.open calls in the receiver modules"
    named = {"OPEN_READ", "OPEN_APPEND", "OPEN_NEW", "I.OPEN_READ", "I.OPEN_APPEND", "I.OPEN_NEW"}
    missing = [item for item in opens if "O_NONBLOCK" not in item[1] and item[1] not in named]
    assert missing == [], missing
    # Named flag constants must themselves include O_NONBLOCK.
    inbox_src = (Path(__file__).resolve().parents[3] / "src/guppi/r0/inbox.py").read_text()
    for name in ("OPEN_READ", "OPEN_APPEND", "OPEN_NEW"):
        line = [ln for ln in inbox_src.splitlines() if ln.startswith(f"{name} =")]
        assert line and "O_NONBLOCK" in line[0], line
