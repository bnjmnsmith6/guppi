"""Re-check must-fixes MF-A..E at the current head (Bedrock re-check of 9d4db40).

Loopback tests bind on 127.0.0.1 only. Throwaway keys; example entity only.
"""
from __future__ import annotations

import json
import socket
import threading
import time
from datetime import timedelta

import pytest

from r0_helpers import THROWAWAY_KEY
from r0_receiver_util import BIND, T0, ensure_loopback, free_loopback_port, http_post, make_trial, signed, write_owner

from guppi.r0 import defaults as D
from guppi.r0 import kill as K
from guppi.r0 import receiver as R
from guppi.r0 import verify as V


def _digest(i: int) -> str:
    width = D.REPLAY_DIGEST_BYTES * 2
    return f"{i:0{width}x}"[-width:]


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


# --- MF-A: restart dead-end ---

def test_mfa_start_stop_with_no_push_can_restart(tmp_path):
    """A start then stop before the first accepted push must not brick the next start."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.write_counts_line(now=T0)
    rec.close()
    assert paths["log"].is_file() and paths["log"].stat().st_size > 0
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec2.close()


@pytest.mark.r0_loopback
def test_mfa_serve_start_stop_with_no_push_can_restart(tmp_path):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(rec)
    _stop(rec, thread)
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec2.close()


def test_mfa_erasures_log_outside_an_empty_trial_is_not_history(tmp_path):
    """erase-trial leaves erasures.log outside the trial dir; a fresh trial folder must still start."""
    paths = make_trial(tmp_path)
    write_owner(
        paths["erasures"],
        json.dumps({"ts": "2026-11-18", "kind": "erase", "files_removed": 1,
                    "records_removed": 1, "bytes": 10}) + "\n",
    )
    assert paths["erasures"].stat().st_size > 0
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()


def test_mfa_missing_replay_with_an_inbox_still_refuses(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*signed(seq=1), received_at=T0).accepted
    rec.close()
    replay = paths["trial"] / R.REPLAY_NAME
    assert replay.is_file()
    replay.unlink()
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "replay"


# --- MF-B: trim must be bounded ---

def test_mfb_save_replay_trim_does_not_reserialize_once_per_dropped_digest(tmp_path, monkeypatch):
    """Dropping to the cap must be one pass or binary-search bounded, not one digest per loop."""
    path = tmp_path / "replay.json"
    # 40 in-window digests; a tight cap forces a large drop.
    seen = tuple((_digest(i), T0 + timedelta(seconds=i)) for i in range(40))
    state = V.ReplayState(epoch="0123456789abcdef", seq=40, resets=0, seen=seen)
    full = R._payload_from_state(state, T0 + timedelta(seconds=40))
    mac = R._replay_mac(THROWAWAY_KEY, full)
    full_size = len(json.dumps({**full, "m": mac}, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True).encode()) + 1
    monkeypatch.setattr(D, "REPLAY_MAX_BYTES", max(200, full_size // 3))
    calls = {"n": 0}
    real = R._replay_mac

    def counted(key, payload):
        calls["n"] += 1
        return real(key, payload)

    monkeypatch.setattr(R, "_replay_mac", counted)
    R.save_replay(path, state, THROWAWAY_KEY, T0 + timedelta(seconds=40))
    kept = json.loads(path.read_text())["s"]
    dropped = 40 - len(kept)
    assert dropped >= 10
    # One-at-a-time trim would MAC once per dropped digest (plus the first attempt).
    assert calls["n"] <= 2 * ((40).bit_length() + 3)


@pytest.mark.r0_loopback
def test_mfb_kill_exits_within_5s_at_ten_thousand_digests(tmp_path):
    """Spec bound: KILL-to-exit stays under 5 s even with 10k in-window digests."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    seen = tuple((_digest(i), T0 + timedelta(seconds=min(i, 2000))) for i in range(10000))
    rec._state = V.ReplayState(epoch="0123456789abcdef", seq=10000, resets=0, seen=seen)
    thread = _start(rec)
    try:
        started = time.monotonic()
        raw, sig = signed(epoch="0123456789abcdef", seq=10001,
                          sent_at="2026-11-18T19:29:59.000000Z")

        def _post():
            try:
                http_post(BIND, port, raw, sig, timeout=6.0)
            except OSError:
                pass

        poster = threading.Thread(target=_post, name="r0-post", daemon=True)
        poster.start()
        time.sleep(0.05)
        K.request_stop(paths["trial"])
        thread.join(5.0)
        assert not thread.is_alive(), "serve_forever did not exit within 5 s after KILL at 10k digests"
        assert time.monotonic() - started < 5.0
        poster.join(1.0)
    finally:
        if thread.is_alive():
            rec.shutdown()
            thread.join(3.0)
        rec.close()


# --- MF-C: rollback across an epoch ---

def test_mfc_older_replay_from_before_a_new_epoch_is_refused(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*signed(epoch="0123456789abcdef", seq=1), received_at=T0).accepted
    assert rec.handle(*signed(epoch="0123456789abcdef", seq=2,
                              sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0).accepted
    replay = paths["trial"] / R.REPLAY_NAME
    older = replay.read_bytes()
    assert rec.handle(*signed(epoch="fedcba9876543210", seq=1,
                              sent_at="2026-11-18T19:29:58.000000Z"), received_at=T0).accepted
    rec.close()
    write_owner(replay, older)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "replay"


# --- MF-D: pin kill exit, exit counts line, socket close ---

@pytest.mark.r0_loopback
def test_mfd_stall_mid_body_plus_kill_exits_within_5s(tmp_path):
    """The mid-read kill check must stop a stalled body; the 5 s bound is the spec."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(rec)
    try:
        conn = socket.create_connection((BIND, port), timeout=2.0)
        conn.sendall(b"POST /guppi-r0 HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 40\r\n\r\npartial")
        started = time.monotonic()
        K.request_stop(paths["trial"])
        thread.join(5.0)
        assert not thread.is_alive(), "serve_forever stayed up more than 5 s after KILL mid-read"
        assert time.monotonic() - started < 5.0
    finally:
        try:
            conn.close()
        except OSError:
            pass
        if thread.is_alive():
            _stop(rec, thread)
        rec.close()


@pytest.mark.r0_loopback
def test_mfd_exit_writes_a_counts_line_and_closes_the_socket_first(tmp_path):
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(rec)
    status_during_counts = {}
    original = rec.write_counts_line

    def wrapped(now=None):
        status_during_counts["listen"] = rec._listen
        try:
            socket.create_connection((BIND, port), timeout=0.2).close()
            status_during_counts["connected"] = True
        except OSError:
            status_during_counts["connected"] = False
        return original(now=now)

    rec.write_counts_line = wrapped
    try:
        http_post(BIND, port, *signed(seq=1))
    finally:
        _stop(rec, thread)
        rec.close()
    assert paths["log"].is_file()
    last = json.loads(paths["log"].read_text().splitlines()[-1])
    assert last["kind"] == "counts"
    assert last["accepted"] >= 1
    assert status_during_counts.get("connected") is False
    assert status_during_counts.get("listen") is None


# --- MF-E: host_only_cidrs may only narrow ---

def test_mfe_host_only_cidrs_slash28_refuses_192_168_56_200():
    """Bedrock probe: with 192.168.56.0/28 set, 192.168.56.200 must be refused."""
    narrow = ["192.168.56.0/28"]
    assert R.valid_bind("192.168.56.1", cidrs=narrow) is True
    assert R.valid_bind("192.168.56.200", cidrs=narrow) is False
    assert R.valid_bind("127.0.0.1", cidrs=narrow) is False
