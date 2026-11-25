"""R0-PR2: kill switch (spec section 6; tests R0-TV-14 and the receiver half of R0-TV-32).

Any entry named KILL in the trial directory (file, directory, symlink, unreadable or empty) means stop.  An error just checking
the directory also means killed (fail closed).  `r0 stop` is request_stop().  Written before `guppi.r0.kill` and the receiver.
"""
from __future__ import annotations

import os
import pytest

from r0_receiver_util import T0, make_trial, signed

from guppi.r0 import kill as K
from guppi.r0 import receiver as R


STOPPED = "R0 is stopped by the owner; no current reading"


def test_r0_tv_14_no_kill_is_not_killed(tmp_path):
    paths = make_trial(tmp_path)
    assert K.is_killed(paths["trial"]) is False
    assert K.adapter_must_stop(paths["trial"]) is False
    assert K.status_answer(paths["trial"]) is None


@pytest.mark.parametrize("how", ["file", "empty", "directory", "symlink"])
def test_r0_tv_14_kill_entry_forms(tmp_path, how):
    paths = make_trial(tmp_path)
    target = paths["trial"] / "KILL"
    if how == "directory":
        target.mkdir()
    elif how == "symlink":
        other = paths["trial"] / "other"
        other.write_text("")
        target.symlink_to(other)
    else:
        target.write_text("" if how == "empty" else "stop")
    assert K.is_killed(paths["trial"]) is True
    assert K.adapter_must_stop(paths["trial"]) is True
    assert K.status_answer(paths["trial"]) == STOPPED


def test_r0_tv_14_unreadable_kill_means_stop(tmp_path):
    paths = make_trial(tmp_path)
    target = paths["trial"] / "KILL"
    target.write_bytes(b"x")
    os.chmod(target, 0)
    try:
        assert K.is_killed(paths["trial"]) is True
        assert K.status_answer(paths["trial"]) == STOPPED
    finally:
        os.chmod(target, 0o600)


def test_r0_tv_14_stat_error_on_the_trial_directory_means_killed(tmp_path):
    paths = make_trial(tmp_path)
    os.chmod(paths["trial"], 0)
    try:
        try:
            os.listdir(paths["trial"])
            searchable = True
        except OSError:
            searchable = False
        if not searchable:
            # The usual case: a non-root process cannot search a mode-0 directory, so the check errors and is killed.
            assert K.is_killed(paths["trial"]) is True
            assert K.adapter_must_stop(paths["trial"]) is True
            assert K.status_answer(paths["trial"]) == STOPPED
        # Root (for example unshare -r) can still search; the portable fail-closed case is the non-directory test below.
    finally:
        os.chmod(paths["trial"], 0o700)


def test_r0_tv_14_a_non_directory_trial_path_means_killed(tmp_path):
    """A portable fail-closed case: the existence check errors with ENOTDIR."""
    path = tmp_path / "not-a-dir"
    path.write_text("x")
    assert K.is_killed(path) is True
    assert K.adapter_must_stop(path) is True
    assert K.status_answer(path) == STOPPED


def test_r0_tv_14_missing_trial_directory_means_killed(tmp_path):
    missing = tmp_path / "no-such-trial"
    assert K.is_killed(missing) is True
    assert K.status_answer(missing) == STOPPED


def test_r0_tv_14_r0_stop_creates_a_kill_entry(tmp_path):
    paths = make_trial(tmp_path)
    K.request_stop(paths["trial"])
    assert (paths["trial"] / "KILL").exists()
    assert K.is_killed(paths["trial"]) is True
    assert K.status_answer(paths["trial"]) == STOPPED


def test_r0_tv_14_only_the_exact_name_counts(tmp_path):
    paths = make_trial(tmp_path)
    for name in ("kill", "Kill", "KILL.txt", "KILL ", "_KILL", "KILL.dat"):
        (paths["trial"] / name).write_text("x")
    assert K.is_killed(paths["trial"]) is False


def test_r0_tv_14_is_killed_never_raises(tmp_path):
    # A permission error must not escape; it is itself a kill.
    assert K.is_killed(tmp_path / "missing") is True
    paths = make_trial(tmp_path)
    os.chmod(paths["trial"], 0)
    try:
        K.is_killed(paths["trial"])
    finally:
        os.chmod(paths["trial"], 0o700)


def test_r0_tv_14_handle_drops_and_does_not_store(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    raw, headers = signed()
    rec.handle(raw, headers, received_at=T0)
    assert rec.inbox_count() == 1
    K.request_stop(paths["trial"])
    raw2, headers2 = signed(seq=2, sent_at="2026-11-18T19:30:00.000000Z")
    result = rec.handle(raw2, headers2, received_at=T0)
    assert result.reason == "KILLED"
    assert rec.inbox_count() == 1
    assert rec.counts["dropped"]["KILLED"] == 1
    assert result.status == 204 and result.body == b""


def test_r0_tv_32_no_inbox_record_after_kill_appears(tmp_path):
    """Receiver half of R0-TV-32: once a KILL entry exists, a later handle must not append."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    K.request_stop(paths["trial"])
    # Even a body that would otherwise verify must not be written.
    rec.handle(*signed(), received_at=T0)
    assert rec.inbox_count() == 0
    assert paths["inbox"].exists() is False or paths["inbox"].read_text() == ""
