"""R0-PR2 follow-up: durable epoch-reset and replay state, future-timestamp rejection, required rate count,
and tests that kill real mutation survivors.  Written before the persistence and future-bound code existed.
"""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from r0_helpers import ENTITY
from r0_receiver_util import T0, Clock, make_trial, signed, write_owner

from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import kill as K
from guppi.r0 import receiver as R
from guppi.r0 import verify as V


def test_epoch_reset_and_replay_state_survive_a_restart(tmp_path):
    """The epoch-reset limit and replay window are durable, not only in memory (Bedrock PR1 Q3 / PR2 steering)."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    first = rec.handle(*signed(seq=1), received_at=T0)
    assert first.accepted
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    replay = rec2.handle(*signed(seq=1), received_at=T0)
    assert replay.reason == "REPLAY"
    assert rec2.inbox_count() == 1
    older = rec2.handle(*signed(seq=0, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    assert older.reason == "REPLAY"


def test_second_new_epoch_is_refused_after_a_restart(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(epoch="0123456789abcdef", seq=1), received_at=T0)
    rec.handle(*signed(epoch="fedcba9876543210", seq=1, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=T0)
    third = rec2.handle(*signed(epoch="aaaaaaaaaaaaaaaa", seq=1, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    assert third.reason == "REPLAY_SECOND_EPOCH"
    assert rec2.inbox_count() == 2  # first + one reset, not the third epoch


def test_replay_second_epoch_writes_a_counts_line_while_the_receiver_is_still_running(tmp_path):
    """MF5 interface: the adapter reads receiver.log while the receiver is still up.

    A REPLAY_SECOND_EPOCH drop must flush a counts-only line immediately, without close() or
    serve_forever exiting. A plain REPLAY drop must not.
    """
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*signed(epoch="0123456789abcdef", seq=1), received_at=T0).accepted
    assert rec.handle(*signed(epoch="fedcba9876543210", seq=1,
                              sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0).accepted
    replayed = rec.handle(*signed(epoch="fedcba9876543210", seq=1,
                                  sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    assert replayed.reason == "REPLAY"
    assert not paths["log"].exists(), "a plain REPLAY drop must not flush the counts log mid-run"

    third = rec.handle(*signed(epoch="aaaaaaaaaaaaaaaa", seq=1,
                               sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    assert third.reason == "REPLAY_SECOND_EPOCH"
    assert rec.counts["dropped"].get("REPLAY_SECOND_EPOCH", 0) >= 1
    assert paths["log"].is_file()
    last = json.loads(paths["log"].read_text().splitlines()[-1])
    assert last["kind"] == "counts"
    assert last["ts"] == I.fmt_utc(T0)
    assert last["dropped"].get("REPLAY_SECOND_EPOCH", 0) >= 1
    assert "entity_id" not in last and "state" not in last
    rec.close()


def test_damaged_replay_file_refuses_to_start(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(), received_at=T0)
    rec.close()
    replay_path = paths["trial"] / "replay.json"
    assert replay_path.is_file()
    write_owner(replay_path, "{")  # truncated
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word in {"replay", "config"}


def test_future_sent_at_over_10_min_is_clock_skew_and_not_stored(tmp_path):
    """Bedrock must-fix 5: more than the 10-minute skew window ahead is CLOCK_SKEW, never stored."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    edge = rec.handle(*signed(sent_at="2026-11-18T19:40:00.000000Z"), received_at=T0)
    assert edge.accepted and edge.reason is None
    over = rec.handle(*signed(seq=2, sent_at="2026-11-18T19:40:00.000001Z"), received_at=T0)
    assert over.reason == "CLOCK_SKEW"
    week = rec.handle(*signed(seq=3, sent_at="2026-11-25T19:30:00.000000Z"), received_at=T0)
    assert week.reason == "CLOCK_SKEW"
    assert rec.inbox_count() == 1
    assert rec.counts["dropped"]["CLOCK_SKEW"] == 2


def test_handle_always_passes_the_rate_count(tmp_path, monkeypatch):
    """requests_last_minute is required (no fail-open default). The receiver always computes and passes it."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    seen = []
    real = V.verify

    def wrapped(*a, **kw):
        seen.append(kw.get("requests_last_minute", ...))
        return real(*a, **kw)

    monkeypatch.setattr(V, "verify", wrapped)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.handle(*signed(seq=2, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    assert seen == [0, 1]
    assert all(type(n) is int for n in seen)


def test_already_killed_handle_does_not_call_verify(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    K.request_stop(paths["trial"])
    monkeypatch.setattr(V, "verify", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("verify must not run when killed")))
    result = rec.handle(*signed(), received_at=T0)
    assert result.reason == "KILLED"
    assert rec.inbox_count() == 0


def test_kill_between_verify_and_append_does_not_store(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    real = K.is_killed
    calls = {"n": 0}

    def after_verify(path, dir_fd=None):
        calls["n"] += 1
        if calls["n"] >= 2:
            return True
        return real(path, dir_fd=dir_fd)

    monkeypatch.setattr(K, "is_killed", after_verify)
    result = rec.handle(*signed(), received_at=T0)
    assert result.reason == "KILLED"
    assert rec.inbox_count() == 0


def test_port_1_and_65535_are_accepted(tmp_path):
    for port in (1, 65535):
        paths = make_trial(tmp_path / str(port), port=port)
        rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
        assert rec.port == port


def test_exact_trial_end_plus_7_days_refuses(tmp_path):
    paths = make_trial(tmp_path, trial_end="2026-11-18")
    # Chicago midnight of trial_end 2026-11-18 plus 7 days == 2026-11-25 00:00 CT == 06:00 UTC.
    boundary = I.parse_utc("2026-11-25T06:00:00.000000Z")
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=boundary)
    assert raised.value.word == "expired"
    just_before = boundary - timedelta(microseconds=1)
    rec = R.Receiver.from_config(paths["cfg_path"], now=just_before)
    assert rec.entity_id == ENTITY


def test_malformed_or_missing_config_pieces_refuse(tmp_path):
    paths = make_trial(tmp_path)
    write_owner(paths["cfg_path"], "{")
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"

    paths = make_trial(tmp_path / "bad-end", extra={"trial_end": "18-11-2026"})
    # extra= updates after defaults, so trial_end in cfg becomes invalid; but make_trial also sets trial_end kw...
    # We overwrite via extra.
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"

    paths = make_trial(tmp_path / "missing-trial")
    # Remove the trial directory.
    import shutil
    shutil.rmtree(paths["trial"])
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_config_file_of_exactly_4096_bytes_loads_and_4097_is_refused(tmp_path):
    """Pin the MAX_FILE boundary: 4096 is accepted, 4097 is refused (kills size > vs >=)."""
    import os
    paths = make_trial(tmp_path)
    raw = paths["cfg_path"].read_bytes()
    pad = R.MAX_FILE - len(raw)
    assert pad >= 0
    os.chmod(paths["cfg_path"], 0o600)
    paths["cfg_path"].write_bytes(raw + b" " * pad)
    os.chmod(paths["cfg_path"], 0o600)
    assert paths["cfg_path"].stat().st_size == R.MAX_FILE
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.entity_id == ENTITY

    paths = make_trial(tmp_path / "over")
    raw = paths["cfg_path"].read_bytes()
    os.chmod(paths["cfg_path"], 0o600)
    paths["cfg_path"].write_bytes(raw + b" " * (R.MAX_FILE + 1 - len(raw)))
    os.chmod(paths["cfg_path"], 0o600)
    assert paths["cfg_path"].stat().st_size == R.MAX_FILE + 1
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_multicast_bind_address_is_refused(tmp_path):
    paths = make_trial(tmp_path, bind="224.0.0.1")
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "bind"


def test_kept_records_do_not_write_an_erase_line_and_files_removed_is_exact(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.handle(*signed(seq=2, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    assert not paths["erasures"].exists() or paths["erasures"].read_text() == ""
    clock = Clock(T0 + D.INBOX_RETENTION + timedelta(seconds=1))
    rec.clock = clock
    rec.handle(*signed(seq=3, sent_at=clock.t.strftime("%Y-%m-%dT%H:%M:%S.%fZ")), received_at=clock())
    lines = [json.loads(l) for l in paths["erasures"].read_text().splitlines()]
    assert lines[-1]["records_removed"] == 2
    assert lines[-1]["files_removed"] == 0  # inbox was rewritten, not deleted
    # Now age the last record out so the inbox file itself is removed.
    rec.clock = Clock(clock.t + D.INBOX_RETENTION + timedelta(seconds=1))
    rec.purge()
    lines = [json.loads(l) for l in paths["erasures"].read_text().splitlines()]
    assert lines[-1]["records_removed"] == 1
    assert lines[-1]["files_removed"] == 1
    assert not paths["inbox"].exists()


def test_requests_count_increments_by_one(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.handle(*signed(seq=2, sent_at="2026-11-18T19:29:59.000000Z"), received_at=T0)
    rec.handle(signed()[0], ["v1=" + "00" * 32], received_at=T0)
    assert rec.counts["requests"] == 3
    assert rec.counts["accepted"] == 2


def test_rate_window_is_60_seconds(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    # After exactly 60 s the first request is out of the window.
    rec.clock = Clock(T0 + timedelta(seconds=60))
    seen = []
    real = V.verify

    def wrapped(*a, **kw):
        seen.append(kw["requests_last_minute"])
        return real(*a, **kw)

    import guppi.r0.verify as verify_mod
    verify_mod.verify = wrapped
    try:
        rec.handle(*signed(seq=2, sent_at="2026-11-18T19:30:59.000000Z"), received_at=T0 + timedelta(seconds=60))
    finally:
        verify_mod.verify = real
    assert seen == [0]


def test_erase_and_replay_files_are_owner_only(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.handle(*signed(seq=1), received_at=T0)
    rec.clock = Clock(T0 + D.INBOX_RETENTION + timedelta(seconds=1))
    rec.handle(*signed(seq=2, sent_at=rec.clock().strftime("%Y-%m-%dT%H:%M:%S.%fZ")), received_at=rec.clock())
    for path in (paths["erasures"], paths["trial"] / "replay.json", paths["inbox"], paths["log"] if paths["log"].exists() else paths["erasures"]):
        if not path.exists():
            continue
        assert path.stat().st_mode & 0o077 == 0, path
