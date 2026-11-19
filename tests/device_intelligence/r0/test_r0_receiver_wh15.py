"""WH-15 regression: log hygiene and a partial inbox write that then raises ENOSPC.

Loopback only; throwaway keys; example entity only. The disk is not filled; os.write is injected.
"""
from __future__ import annotations

import errno
import json
import os
import threading
from pathlib import Path

import pytest

from r0_helpers import ENTITY
from r0_receiver_util import BIND, T0, ensure_loopback, free_loopback_port, http_post, make_trial, sign, signed

from guppi.r0 import receiver as R


HEX64 = "ab" * 32


def _fd_path(fd) -> str:
    try:
        return os.readlink(f"/proc/self/fd/{int(fd)}")
    except OSError:
        return ""


def _partial_inbox_write(monkeypatch):
    """os.write on the inbox tmp file writes half the line, then raises ENOSPC. Other writes go through."""
    real = os.write
    seen = {"hits": 0}

    def wrapped(fd, data):
        name = os.path.basename(_fd_path(fd))
        if seen["hits"] == 0 and name.startswith("inbox.jsonl.") and name.endswith(".tmp"):
            seen["hits"] += 1
            mid = max(1, len(data) // 2)
            real(fd, data[:mid])
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(fd, data)

    monkeypatch.setattr(os, "write", wrapped)
    return seen


def _bytes_under(*roots: Path) -> bytes:
    chunks = []
    for root in roots:
        if root is None or not root.exists():
            continue
        if root.is_file():
            try:
                chunks.append(root.read_bytes())
            except OSError:
                pass
            continue
        for dirpath, _, files in os.walk(root):
            for name in files:
                path = Path(dirpath) / name
                try:
                    chunks.append(path.read_bytes())
                except OSError:
                    pass
    return b"\n".join(chunks)


def _assert_well_formed_inbox(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    text = path.read_text()
    if text and not text.endswith("\n"):
        raise AssertionError("inbox is missing a trailing newline")
    for line in text.splitlines():
        assert line, "inbox has a blank line (possible tear)"
        rows.append(json.loads(line))
    return rows


def _start(rec):
    ready = threading.Event()
    rec.listening = ready
    thread = threading.Thread(target=rec.serve_forever, name="r0-receiver", daemon=True)
    thread.start()
    assert ready.wait(2.0), "the receiver did not start listening"
    return thread


def _stop(rec, thread, timeout=3.0):
    rec.shutdown()
    thread.join(timeout)
    assert not thread.is_alive(), "the receiver thread did not exit"


def test_wh15_signed_non_json_body_is_dropped_and_leaves_no_secrets(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    raw = b"not-json " + ENTITY.encode("ascii") + b" " + HEX64.encode("ascii")
    result = rec.handle(raw, sign(raw), received_at=T0)
    assert result.accepted is not True
    assert result.reason == "NOT_JSON"
    rec.close()
    blob = _bytes_under(paths["trial"], paths["erasures"], paths["log"])
    assert raw not in blob
    assert ENTITY.encode("ascii") not in blob
    assert HEX64.encode("ascii") not in blob


def test_wh15_partial_inbox_write_enospc_is_counted_and_does_not_raise(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    seen = _partial_inbox_write(monkeypatch)
    raw, sig = signed(seq=1)
    result = rec.handle(raw, sig, received_at=T0)
    assert seen["hits"] == 1
    assert result.accepted is not True
    assert result.reason == "WRITE_FAIL"
    assert rec.counts["dropped"].get("WRITE_FAIL", 0) >= 1
    assert rec.inbox_count() == 0
    assert _assert_well_formed_inbox(paths["inbox"]) == []
    leftover = list(paths["trial"].glob("inbox.jsonl*.tmp"))
    assert leftover == []
    blob = _bytes_under(paths["trial"], paths["erasures"], paths["log"])
    assert raw not in blob
    rec.close()
    monkeypatch.undo()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    later, later_sig = signed(seq=2, sent_at="2026-11-18T19:30:01.000000Z")
    accepted = rec2.handle(later, later_sig, received_at=T0)
    assert accepted.accepted is True
    rows = _assert_well_formed_inbox(paths["inbox"])
    assert len(rows) == 1
    assert rows[0]["seq"] == 2
    rec2.close()


@pytest.mark.r0_loopback
def test_wh15_partial_inbox_write_enospc_over_loopback_keeps_serving(tmp_path, monkeypatch):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    seen = _partial_inbox_write(monkeypatch)
    thread = _start(rec)
    try:
        first, first_sig = signed(seq=1)
        status, body_out, _ = http_post(BIND, port, first, first_sig)
        assert status == 204 and body_out == b""
        assert seen["hits"] == 1
        assert thread.is_alive(), "serve_forever did not survive the disk-full write"
        assert rec.counts["dropped"].get("WRITE_FAIL", 0) >= 1
        assert rec.inbox_count() == 0
        assert _assert_well_formed_inbox(paths["inbox"]) == []
        blob = _bytes_under(paths["trial"], paths["erasures"], paths["log"])
        assert first not in blob
        later, later_sig = signed(seq=2, sent_at="2026-11-18T19:30:01.000000Z")
        status, body_out, _ = http_post(BIND, port, later, later_sig)
        assert status == 204 and body_out == b""
        assert thread.is_alive()
        rows = _assert_well_formed_inbox(paths["inbox"])
        assert len(rows) == 1
        assert rows[0]["seq"] == 2
    finally:
        _stop(rec, thread)
        rec.close()
