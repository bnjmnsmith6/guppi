"""Mid-run expiry: when trial_end plus 7 days passes while the receiver is running.

Injected clock only. Loopback tests bind on 127.0.0.1. Throwaway keys; example entity only.
"""
from __future__ import annotations

import json
import threading
from datetime import timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

import pytest

from r0_helpers import ENTITY
from r0_receiver_util import BIND, Clock, ensure_loopback, free_loopback_port, http_post, make_trial, signed, write_owner

from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import kill as K
from guppi.r0 import receiver as R


# trial_end "2026-11-18" plus 7 days is Chicago midnight 2026-11-25 (06:00 UTC).
TRIAL_END = "2026-11-18"
BOUNDARY = I.parse_utc("2026-11-25T06:00:00.000000Z")
JUST_BEFORE = BOUNDARY - timedelta(microseconds=1)


def _signed(seq: int, when):
    return signed(seq=seq, sent_at=I.fmt_utc(when))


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


def _erase_lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def _assert_purged(paths, *, raw=None):
    inbox = paths["inbox"]
    replay = paths["trial"] / R.REPLAY_NAME
    assert (not inbox.exists()) or inbox.read_text() == ""
    assert (not replay.exists()) or replay.is_symlink() is False and replay.stat().st_size == 0
    assert not replay.exists(), "replay data must be removed when the erase date passes"
    leftover = list(paths["trial"].glob("*.tmp"))
    assert leftover == []
    lines = _erase_lines(paths["erasures"])
    assert lines, "a date-only erase line must be written"
    last = lines[-1]
    assert last["kind"] == "erase"
    assert last["ts"] == "2026-11-25"
    assert "T" not in last["ts"]
    assert last["records_removed"] >= 1
    dumped = json.dumps(last)
    assert "state" not in last and "entity_id" not in last
    assert ENTITY not in dumped
    assert "playing" not in dumped
    if raw is not None:
        blob = b""
        for folder in (paths["trial"], paths["erasures"].parent):
            for dirpath, _, files in __import__("os").walk(folder):
                for name in files:
                    try:
                        blob += Path(dirpath, name).read_bytes()
                    except OSError:
                        pass
        # The erase log and counts must not hold the refused body.
        # (The counts log is counts-only; the body must not appear there.)
        if paths["log"].exists():
            assert raw not in paths["log"].read_bytes()
        if paths["erasures"].exists():
            assert raw not in paths["erasures"].read_bytes()


def test_handle_refuses_expired_and_purges_when_the_clock_crosses_the_erase_date(tmp_path):
    """In-process: a reading just before the erase instant is stored; the next one is EXPIRED and data is wiped."""
    paths = make_trial(tmp_path, trial_end=TRIAL_END)
    clock = Clock(JUST_BEFORE)
    rec = R.Receiver.from_config(paths["cfg_path"], clock=clock)
    first, first_sig = _signed(1, JUST_BEFORE)
    accepted = rec.handle(first, first_sig, received_at=JUST_BEFORE)
    assert accepted.accepted is True
    assert rec.inbox_count() == 1
    assert (paths["trial"] / R.REPLAY_NAME).is_file()

    clock.t = BOUNDARY
    later, later_sig = _signed(2, BOUNDARY)
    result = rec.handle(later, later_sig, received_at=BOUNDARY)
    assert result.accepted is not True
    assert result.reason == "EXPIRED"
    assert rec.counts["dropped"].get("EXPIRED", 0) >= 1
    assert rec.inbox_count() == 0
    _assert_purged(paths, raw=later)

    # A further request is still refused and stores nothing.
    again, again_sig = _signed(3, BOUNDARY)
    result = rec.handle(again, again_sig, received_at=BOUNDARY)
    assert result.reason == "EXPIRED"
    assert rec.inbox_count() == 0
    assert not (paths["trial"] / R.REPLAY_NAME).exists()
    rec.close()


def _post_at_boundary(rec, port, raw, sig):
    """POST at the erase instant. Either the receiver answers 204 and counts EXPIRED, or its idle loop (expiry check
    every 0.25 s) has already purged and closed the socket, so the connect is refused or reset (Bedrock N4: a test
    race, not a product bug). Callers then assert the purge and the thread exit either way.

    Only a refused or reset connection is tolerated (Bedrock fix3 nit): a timeout or a bad HTTP reply still fails."""
    try:
        status, body_out, _ = http_post(BIND, port, raw, sig, timeout=2.0)
    except (ConnectionRefusedError, ConnectionResetError):
        return "refused"
    assert status == 204 and body_out == b""
    assert rec.counts["dropped"].get("EXPIRED", 0) >= 1
    return "expired"


@pytest.mark.r0_loopback
def test_serve_forever_boundary_post_after_the_idle_loop_already_exited(tmp_path):
    """Bedrock N4: the idle loop checks expiry every 0.25 s and may purge and exit before the boundary POST connects.

    Forces that ordering (the loop is allowed to exit first). The data must be purged and the thread gone either way.
    """
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, trial_end=TRIAL_END, port=port)
    clock = Clock(JUST_BEFORE)
    rec = R.Receiver.from_config(paths["cfg_path"], clock=clock)
    thread = _start(rec)
    try:
        first, first_sig = _signed(1, JUST_BEFORE)
        status, _body, _ = http_post(BIND, port, first, first_sig)
        assert status == 204 and rec.inbox_count() == 1
        clock.t = BOUNDARY
        thread.join(3.0)
        assert not thread.is_alive(), "serve_forever must exit on its own at the erase instant"
        later, later_sig = _signed(2, BOUNDARY)
        _post_at_boundary(rec, port, later, later_sig)
        assert rec.inbox_count() == 0
        _assert_purged(paths, raw=later)
    finally:
        if thread.is_alive():
            _stop(rec, thread)
        rec.close()


@pytest.mark.r0_loopback
def test_serve_forever_exits_cleanly_when_the_clock_crosses_the_erase_date(tmp_path):
    """Loopback: the POST that lands on the erase instant is refused, data is wiped, and the thread exits."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, trial_end=TRIAL_END, port=port)
    clock = Clock(JUST_BEFORE)
    rec = R.Receiver.from_config(paths["cfg_path"], clock=clock)
    thread = _start(rec)
    try:
        first, first_sig = _signed(1, JUST_BEFORE)
        status, body_out, _ = http_post(BIND, port, first, first_sig)
        assert status == 204 and body_out == b""
        assert rec.inbox_count() == 1
        assert (paths["trial"] / R.REPLAY_NAME).is_file()

        clock.t = BOUNDARY
        later, later_sig = _signed(2, BOUNDARY)
        _post_at_boundary(rec, port, later, later_sig)
        assert rec.inbox_count() == 0
        _assert_purged(paths, raw=later)

        thread.join(3.0)
        assert not thread.is_alive(), "serve_forever must exit cleanly after the erase date"
        # The listen socket is closed; a further POST cannot be stored.
        with pytest.raises(OSError):
            http_post(BIND, port, * _signed(3, BOUNDARY), timeout=1.0)
        assert rec.inbox_count() == 0
        assert not (paths["trial"] / R.REPLAY_NAME).exists()
    finally:
        if thread.is_alive():
            _stop(rec, thread)
        rec.close()


def test_erase_instant_matches_the_start_time_boundary():
    """The mid-run erase instant is Chicago midnight of trial_end plus 7 days, same as start-time."""
    assert D.DB_DELETE_AFTER_TRIAL == timedelta(days=7)
    assert BOUNDARY == I.parse_utc("2026-11-25T06:00:00.000000Z")
    assert BOUNDARY.astimezone(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M") == "2026-11-25 00:00"

def test_from_config_erases_at_the_erase_date_even_if_a_kill_file_exists(tmp_path):
    """Start-time: a KILL file must not skip the trial+7 erase. KILL stops intake, never deletion."""
    paths = make_trial(tmp_path, trial_end=TRIAL_END)
    write_owner(
        paths["inbox"],
        json.dumps({"received_at": "2026-11-18T19:30:00.000000Z", "state": "playing"}) + "\n",
        0o600,
    )
    K.request_stop(paths["trial"])
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=BOUNDARY)
    assert raised.value.word == "expired"
    _assert_purged(paths)


def test_serve_forever_erases_at_the_erase_date_even_if_already_killed(tmp_path):
    """If serve_forever starts after both a KILL and the erase instant, it still purges, then exits."""
    paths = make_trial(tmp_path, trial_end=TRIAL_END)
    clock = Clock(JUST_BEFORE)
    rec = R.Receiver.from_config(paths["cfg_path"], clock=clock)
    first, first_sig = _signed(1, JUST_BEFORE)
    accepted = rec.handle(first, first_sig, received_at=JUST_BEFORE)
    assert accepted.accepted is True
    assert rec.inbox_count() == 1
    try:
        K.request_stop(paths["trial"])
        clock.t = BOUNDARY
        rec.serve_forever()
        assert rec.inbox_count() == 0
        _assert_purged(paths, raw=first)
    finally:
        rec.close()

def test_a_kill_file_alone_does_not_erase_before_the_erase_date(tmp_path):
    """KILL stops intake; it is not itself a deletion. Data stays until trial_end plus 7 days."""
    paths = make_trial(tmp_path, trial_end=TRIAL_END)
    clock = Clock(JUST_BEFORE)
    rec = R.Receiver.from_config(paths["cfg_path"], clock=clock)
    first, first_sig = _signed(1, JUST_BEFORE)
    accepted = rec.handle(first, first_sig, received_at=JUST_BEFORE)
    assert accepted.accepted is True
    assert rec.inbox_count() == 1
    try:
        K.request_stop(paths["trial"])
        rec.serve_forever()
        assert rec.inbox_count() == 1
        assert (paths["trial"] / R.REPLAY_NAME).is_file()
        # No trial+7 erase line for 2026-11-25; the reading is still in the inbox.
        lines = _erase_lines(paths["erasures"])
        assert all(line.get("ts") != "2026-11-25" for line in lines)
    finally:
        rec.close()

def test_erase_instant_is_chicago_midnight_not_utc_midnight(tmp_path):
    """trial_end 2026-11-18 plus 7 days is 2026-11-25 00:00 America/Chicago (06:00 UTC).

    UTC midnight on that date is 6:00 PM CT the day before, and must not erase yet.
    """
    paths = make_trial(tmp_path, trial_end=TRIAL_END)
    utc_midnight = I.parse_utc("2026-11-25T00:00:00.000000Z")
    rec = R.Receiver.from_config(paths["cfg_path"], now=utc_midnight)
    first, first_sig = _signed(1, utc_midnight)
    accepted = rec.handle(first, first_sig, received_at=utc_midnight)
    assert accepted.accepted is True
    assert rec.inbox_count() == 1
    chicago_midnight = I.parse_utc("2026-11-25T06:00:00.000000Z")
    later, later_sig = _signed(2, chicago_midnight)
    result = rec.handle(later, later_sig, received_at=chicago_midnight)
    assert result.accepted is not True
    assert result.reason == "EXPIRED"
    assert rec.inbox_count() == 0
    lines = _erase_lines(paths["erasures"])
    assert lines and lines[-1]["ts"] == "2026-11-25"
    rec.close()
