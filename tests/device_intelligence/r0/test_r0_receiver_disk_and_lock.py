"""Bedrock R0-PR3 must-fixes that land on the receiver: disk-full writes, and a public trial lock.

Loopback only; throwaway keys; no household addresses. Errors are injected; the disk is not filled.
"""
from __future__ import annotations

import errno
import os
from datetime import timedelta

import pytest

from r0_receiver_util import T0, make_trial, signed

from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import receiver as R


def _no_space(code=errno.ENOSPC):
    err = OSError(code, os.strerror(code) if code in errno.errorcode else "No space left on device")
    err.errno = code
    return err


def _patch_write(monkeypatch, *, fail_on=1, code=errno.ENOSPC):
    """Raise on the Nth os.write (1-based). Earlier writes go through."""
    real = os.write
    seen = {"n": 0}

    def wrapped(fd, data):
        seen["n"] += 1
        if seen["n"] >= fail_on:
            raise _no_space(code)
        return real(fd, data)

    monkeypatch.setattr(os, "write", wrapped)
    return seen


def test_enospc_on_replay_save_does_not_crash_refuses_to_store_and_leaves_state_unchanged(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    before = rec._state
    _patch_write(monkeypatch, fail_on=1, code=errno.ENOSPC)
    raw, sig = signed(seq=1)
    result = rec.handle(raw, sig, received_at=T0)
    assert result.accepted is not True
    assert result.reason
    assert rec.inbox_count() == 0
    assert rec._state == before
    assert rec.counts["dropped"].get(result.reason, 0) >= 1
    rec.close()


@pytest.mark.parametrize("code", [errno.ENOSPC, errno.EDQUOT])
def test_disk_full_on_inbox_append_does_not_store_and_keeps_replay_consistent(tmp_path, monkeypatch, code):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    # First os.write is the replay save; the next is the inbox append.
    _patch_write(monkeypatch, fail_on=2, code=code)
    raw, sig = signed(seq=1)
    result = rec.handle(raw, sig, received_at=T0)
    assert result.accepted is not True
    assert rec.inbox_count() == 0
    assert I.list_accepted(paths["inbox"]) == []
    state_seq = rec._state.seq
    rec.close()
    monkeypatch.undo()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec2._state.seq == state_seq
    again = rec2.handle(raw, sig, received_at=T0)
    assert again.accepted is not True
    rec2.close()


def test_enospc_on_the_counts_line_does_not_crash(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    _patch_write(monkeypatch, fail_on=1, code=errno.ENOSPC)
    rec.write_counts_line(now=T0)
    rec.close()


def test_edquot_on_the_erase_log_does_not_crash_handle(tmp_path, monkeypatch):
    """A quota error while appending the erase log must not propagate out of handle."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.close()
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.clock = lambda: T0 + D.INBOX_RETENTION + timedelta(seconds=1)
    # Next accepted row triggers a purge (old row dropped) and an erase-log write.
    # After the new replay save and the rewritten inbox, the erase log is the later write.
    _patch_write(monkeypatch, fail_on=3, code=errno.EDQUOT)
    result = rec.handle(*signed(seq=2, sent_at="2026-11-20T19:29:59.000000Z"),
                        received_at=T0 + D.INBOX_RETENTION + timedelta(seconds=1))
    assert result.accepted is not True or rec.counts["dropped"]
    rec.close()


def test_trial_lock_is_a_public_context_manager_the_adapter_can_import(tmp_path):
    paths = make_trial(tmp_path)
    assert callable(getattr(R, "trial_lock", None))
    with R.trial_lock(paths["trial"]):
        I.purge(paths["inbox"], paths["erasures"], T0)
        with pytest.raises(R.RefuseToStart) as raised:
            R.Receiver.from_config(paths["cfg_path"], now=T0)
        assert raised.value.word == "lock"
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()


def test_trial_lock_releases_after_a_body_error(tmp_path):
    paths = make_trial(tmp_path)
    with pytest.raises(RuntimeError):
        with R.trial_lock(paths["trial"]):
            raise RuntimeError("planted")
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
