"""Bedrock #31 fix3 delta (ca2fcf2 / code e4cca3d): blocker B1 and nits, receiver side only.

B1: `r0 stop && r0 erase-trial && mkdir <trial>` in well under the 0.25 s idle tick left the old receiver alive. It
answered pushes and wrote inbox.jsonl and replay.json into the NEW folder, and a second receiver could start there too.
The run must treat a missing or replaced trial folder as killed, and write only through the folder it started in.

Nits: _received_before is False without a save time (old-format replay); the boundary helper only tolerates a refused
or reset connect, never a timeout or a bad HTTP reply.

Loopback tests bind on 127.0.0.1 only. Throwaway keys; example entity only. No real device, network or household data.
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from datetime import timedelta

import pytest

from r0_receiver_util import BIND, T0, ensure_loopback, free_loopback_port, http_post, make_trial, signed

from guppi.r0 import inbox as I
from guppi.r0 import kill as K
from guppi.r0 import receiver as R
from guppi.r0 import verify as V
from guppi.r0.erase import erase_trial

EPOCH_A = "0123456789abcdef"
EPOCH_B = "fedcba9876543210"


def _at(minutes: int):
    return T0 + timedelta(minutes=minutes)


def _signed_at(epoch: str, seq: int, when):
    return signed(epoch=epoch, seq=seq, sent_at=I.fmt_utc(when - timedelta(seconds=1)))


def _start(rec):
    ready = threading.Event()
    rec.listening = ready
    thread = threading.Thread(target=rec.serve_forever, name="r0-receiver-fix4", daemon=True)
    thread.start()
    assert ready.wait(5.0), "the receiver did not start listening within 5 s"
    return thread


def _stop_erase_mkdir(paths) -> None:
    """The scripted reset Bedrock timed at about 0.07 s: r0 stop && r0 erase-trial && mkdir <trial>."""
    K.request_stop(paths["trial"])
    erase_trial(paths["trial"], now=T0, erasures_log=paths["erasures"])
    paths["trial"].mkdir()
    os.chmod(paths["trial"], 0o700)


def _push_quietly(port, raw, sig):
    """A push after the reset. A refused or reset connect, or a connection closed with no reply (the old run saw K2
    right after accept), all mean nothing was served; the test then checks files and the thread. A timeout fails."""
    try:
        status, _body_out, _ = http_post(BIND, port, raw, sig, timeout=5.0)
    except socket.timeout:
        raise
    except OSError:
        return None
    return status


# --- B1: deterministic, no timing ---

def test_handle_after_stop_erase_mkdir_is_killed_and_writes_nothing_into_the_new_folder(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        assert rec.handle(*_signed_at(EPOCH_A, 1, T0), received_at=T0).accepted
        _stop_erase_mkdir(paths)
        result = rec.handle(*_signed_at(EPOCH_A, 2, _at(1)), received_at=_at(1))
        assert not result.accepted
        assert result.reason == "KILLED"
        assert sorted(os.listdir(paths["trial"])) == [], "the old run wrote into the recreated trial folder"
    finally:
        rec.close()
    assert sorted(os.listdir(paths["trial"])) == []


def test_old_run_sees_a_replaced_trial_folder_as_killed_even_with_no_kill_entry(tmp_path):
    """The folder is swapped (rename away, mkdir) with no KILL anywhere: a different folder at the path is killed."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        os.rename(paths["trial"], tmp_path / "moved-away")
        paths["trial"].mkdir()
        os.chmod(paths["trial"], 0o700)
        result = rec.handle(*_signed_at(EPOCH_A, 1, T0), received_at=T0)
        assert result.reason == "KILLED"
        assert sorted(os.listdir(paths["trial"])) == []
    finally:
        rec.close()


def test_missing_trial_folder_is_killed_for_the_running_receiver(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        os.rename(paths["trial"], tmp_path / "moved-away")
        assert rec.handle(*_signed_at(EPOCH_A, 1, T0), received_at=T0).reason == "KILLED"
        assert not paths["trial"].exists()
    finally:
        rec.close()


def test_writes_after_a_late_folder_swap_go_to_the_started_folder_not_the_new_one(tmp_path, monkeypatch):
    """Even if the folder is replaced after every kill check passed, inbox and replay go through the run's own folder
    handle (openat-style), so nothing lands in the new folder at the same path."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        assert rec.handle(*_signed_at(EPOCH_A, 1, T0), received_at=T0).accepted
        old = tmp_path / "old-trial"
        os.rename(paths["trial"], old)
        paths["trial"].mkdir()
        os.chmod(paths["trial"], 0o700)
        monkeypatch.setattr(K, "is_killed", lambda *_a, **_k: False)   # the swap happens after the last check
        result = rec.handle(*_signed_at(EPOCH_A, 2, _at(1)), received_at=_at(1))
        assert result.accepted, "writes through the held folder still work while that folder exists"
        assert sorted(os.listdir(paths["trial"])) == [], "inbox/replay landed in the new folder by path"
        rows = [json.loads(line) for line in (old / "inbox.jsonl").read_text().splitlines() if line]
        assert [r["seq"] for r in rows] == [1, 2]
        assert (old / R.REPLAY_NAME).is_file()
    finally:
        rec.close()


def test_writes_after_erase_and_mkdir_past_every_check_fail_closed_and_leave_the_new_folder_empty(tmp_path,
                                                                                                    monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        assert rec.handle(*_signed_at(EPOCH_A, 1, T0), received_at=T0).accepted
        _stop_erase_mkdir(paths)
        monkeypatch.setattr(K, "is_killed", lambda *_a, **_k: False)
        result = rec.handle(*_signed_at(EPOCH_A, 2, _at(1)), received_at=_at(1))
        assert not result.accepted
        assert sorted(os.listdir(paths["trial"])) == []
        rec.purge(now=_at(3000))
        rec.write_counts_line(now=_at(1))
        assert sorted(os.listdir(paths["trial"])) == []
    finally:
        rec.close()
    assert sorted(os.listdir(paths["trial"])) == []


def test_expiry_purge_of_an_erased_run_never_deletes_files_in_a_new_folder(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    try:
        assert rec.handle(*_signed_at(EPOCH_A, 1, T0), received_at=T0).accepted
        _stop_erase_mkdir(paths)
        planted = paths["trial"] / "inbox.jsonl"
        planted.write_text("{}\n")
        os.chmod(planted, 0o600)
        rec._expire_purge(now=T0 + timedelta(days=60))
        assert planted.exists(), "the old run's expiry purge deleted a file in the new folder"
        assert planted.read_text() == "{}\n", "the old run's expiry purge deleted a file in the new folder"
    finally:
        rec.close()


# --- B1: the scripted reset against a live receiver, repeated ---

@pytest.mark.r0_loopback
@pytest.mark.parametrize("loop", range(10))
def test_stop_erase_mkdir_then_push_old_receiver_writes_nothing_and_exits(tmp_path, loop):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(rec)
    try:
        status, _body, _ = http_post(BIND, port, *_signed_at(EPOCH_A, 1, T0))
        assert status == 204 and rec.inbox_count() == 1
        t0 = time.monotonic()
        _stop_erase_mkdir(paths)
        reset_s = time.monotonic() - t0
        _push_quietly(port, *_signed_at(EPOCH_A, 2, T0))
        _push_quietly(port, *_signed_at(EPOCH_A, 3, T0))
        thread.join(5.0)                  # bounded: returns as soon as the old run exits (Bedrock delta-1: no sleep, at most 5 s)
        alive = thread.is_alive()
        listed = sorted(os.listdir(paths["trial"]))
        assert listed == [], f"old receiver wrote {listed} into the new folder (reset took {reset_s:.3f} s)"
        assert not alive, f"old receiver still alive 5 s after the reset (reset took {reset_s:.3f} s)"
        assert rec.counts["accepted"] == 1
    finally:
        if thread.is_alive():
            rec.shutdown()
            thread.join(3.0)
        rec.close()
    assert sorted(os.listdir(paths["trial"])) == []


@pytest.mark.r0_loopback
def test_second_receiver_after_reset_is_the_only_one_and_the_old_run_cannot_take_over(tmp_path):
    """One receiver per trial: the old run is gone and its handler is KILLED; the new run alone writes the new folder."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    old = R.Receiver.from_config(paths["cfg_path"], now=T0)
    old_thread = _start(old)
    new = None
    new_thread = None
    try:
        assert http_post(BIND, port, *_signed_at(EPOCH_A, 1, T0))[0] == 204
        with pytest.raises(R.RefuseToStart) as exc:     # same folder, still running: second start refused
            R.Receiver.from_config(paths["cfg_path"], now=T0)
        assert exc.value.word == "lock"
        _stop_erase_mkdir(paths)
        old_thread.join(2.0)
        assert not old_thread.is_alive(), "old receiver did not exit after its trial folder was replaced"
        new = R.Receiver.from_config(paths["cfg_path"], now=_at(1))
        new_thread = _start(new)
        assert http_post(BIND, port, *_signed_at(EPOCH_B, 1, _at(1)))[0] == 204
        assert new.inbox_count() == 1
        # The old run, if anything still called into it, cannot write into the new run's folder.
        assert old.handle(*_signed_at(EPOCH_A, 2, _at(1)), received_at=_at(1)).reason == "KILLED"
        rows = [json.loads(line) for line in paths["inbox"].read_text().splitlines() if line]
        assert [(r["epoch"], r["seq"]) for r in rows] == [(EPOCH_B, 1)]
        assert old.counts["accepted"] == 1
    finally:
        for rec, th in ((old, old_thread), (new, new_thread)):
            if rec is None:
                continue
            if th is not None and th.is_alive():
                rec.shutdown()
                th.join(3.0)
            rec.close()


# --- nit: _received_before without a save time ---

def test_received_before_is_false_without_a_save_time():
    row = {"received_at": I.fmt_utc(T0)}
    assert R._received_before(row, None) is False
    assert R._received_before(row, T0 + timedelta(seconds=1)) is True


def _write_old_format_replay(trial, key, state):
    """A replay.json from before fix3: MAC'd payload with no save time "t"."""
    payload = R._payload_from_state(state, T0)
    payload.pop(R.REPLAY_SAVED_AT_KEY)
    doc = dict(payload)
    doc["m"] = R._replay_mac(key, payload)
    path = trial / R.REPLAY_NAME
    path.write_text(json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n")
    os.chmod(path, 0o600)


def test_old_format_replay_with_a_foreign_row_received_before_any_save_still_refuses(tmp_path):
    """Without a save time a foreign-epoch row is always newer (fail closed), however early it was received."""
    paths = make_trial(tmp_path)
    key = paths["key_path"].read_bytes()
    state = V.ReplayState(epoch=EPOCH_A, seq=1, seen=(), resets=0)
    _write_old_format_replay(paths["trial"], key, state)
    rows = [{"entity_id": "media_player.example_tv", "epoch": EPOCH_A, "seq": 1, "kind": "change", "state": "on",
             "received_at": I.fmt_utc(T0 - timedelta(minutes=2))},
            {"entity_id": "media_player.example_tv", "epoch": EPOCH_B, "seq": 1, "kind": "change", "state": "on",
             "received_at": I.fmt_utc(T0 - timedelta(minutes=1))}]
    paths["inbox"].write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    os.chmod(paths["inbox"], 0o600)
    with pytest.raises(R.RefuseToStart) as exc:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert exc.value.word == "replay"


# --- nit: the boundary helper only tolerates refused or reset ---

def _silent_server():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind((BIND, 0))
    srv.listen(4)
    return srv


@pytest.mark.r0_loopback
def test_boundary_helper_does_not_swallow_a_timeout():
    from test_r0_receiver_expire_running import _post_at_boundary
    ensure_loopback()
    srv = _silent_server()          # accepts at the kernel level, never answers
    try:
        with pytest.raises(socket.timeout):
            _post_at_boundary(None, srv.getsockname()[1], *_signed_at(EPOCH_A, 1, T0))
    finally:
        srv.close()


@pytest.mark.r0_loopback
def test_boundary_helper_does_not_swallow_a_bad_http_reply():
    from test_r0_receiver_expire_running import _post_at_boundary
    ensure_loopback()
    srv = _silent_server()
    port = srv.getsockname()[1]

    def answer():
        conn, _ = srv.accept()
        with conn:
            conn.settimeout(2.0)
            try:
                conn.recv(65536)
            except OSError:
                pass
            conn.sendall(b"garbage\r\n\r\n")

    th = threading.Thread(target=answer, daemon=True)
    th.start()
    try:
        with pytest.raises(OSError) as exc:
            _post_at_boundary(None, port, *_signed_at(EPOCH_A, 1, T0))
        assert not isinstance(exc.value, (ConnectionRefusedError, ConnectionResetError))
    finally:
        th.join(3.0)
        srv.close()


# --- kill.is_killed with the held folder handle (added with the fix; the API is new) ---

def test_is_killed_with_dir_fd_tracks_folder_identity(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    fd = os.open(str(trial), os.O_RDONLY | os.O_DIRECTORY)
    try:
        assert K.is_killed(trial, dir_fd=fd) is False
        (trial / K.KILL_NAME).touch()
        assert K.is_killed(trial, dir_fd=fd) is True
        os.unlink(trial / K.KILL_NAME)
        assert K.is_killed(trial, dir_fd=fd) is False
        os.rename(trial, tmp_path / "away")
        assert K.is_killed(trial, dir_fd=fd) is True          # missing
        trial.mkdir()
        assert K.is_killed(trial, dir_fd=fd) is True          # a different folder at the same path
        assert K.is_killed(trial) is False                    # the path-only form (adapter, erase-trial) is unchanged
        os.rmdir(trial)
        os.rename(tmp_path / "away", trial)
        assert K.is_killed(trial, dir_fd=fd) is False         # the same folder back at the path
        os.rmdir(trial)
        trial.mkdir()
        assert K.is_killed(trial, dir_fd=fd) is True          # held folder removed, new one created
    finally:
        os.close(fd)


def test_is_killed_with_a_closed_dir_fd_fails_closed(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    fd = os.open(str(trial), os.O_RDONLY | os.O_DIRECTORY)
    os.close(fd)
    assert K.is_killed(trial, dir_fd=fd) is True


def test_kill_entry_in_the_held_folder_is_found_relative_to_the_handle(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    fd = os.open(str(trial), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.mkdir(trial / K.KILL_NAME)                         # any entry named KILL, even a folder
        assert K.is_killed(trial, dir_fd=fd) is True
    finally:
        os.close(fd)


# --- nit: host_only_cidrs null is refused (behaviour change since fix3, documented in RESULTS item 9) ---

def test_explicit_null_host_only_cidrs_is_a_config_refusal_while_an_absent_key_uses_the_default(tmp_path):
    paths = make_trial(tmp_path / "null", extra={"host_only_cidrs": None})
    with pytest.raises(R.RefuseToStart) as exc:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert exc.value.word == "config"
    absent = make_trial(tmp_path / "absent")
    assert "host_only_cidrs" not in absent["cfg"]
    rec = R.Receiver.from_config(absent["cfg_path"], now=T0)
    rec.close()
