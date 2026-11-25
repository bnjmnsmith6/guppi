"""Bedrock whole-branch recheck (#31 at b3f0e7a) should-fixes and pins, receiver side only.

N1: the receiver never creates the trial folder (erase-trial race).
N3: no false refusal after a failed append on the first push of a new epoch.
N6: a non-list host_only_cidrs is a clean config refusal, not a TypeError.
N7: trial_end is read as a strict ISO calendar date (the adapter's reading).

Loopback tests bind on 127.0.0.1 only. Throwaway keys; example entity only. Errors are injected; the disk is not filled.
"""
from __future__ import annotations

import errno
import os
import threading
from datetime import date, timedelta

import pytest

from r0_receiver_util import (BIND, T0, ensure_loopback, free_loopback_port, http_post, inbox_rows, make_trial,
                              signed, write_owner)

from guppi.r0 import inbox as I
from guppi.r0 import kill as K
from guppi.r0 import receiver as R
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
    thread = threading.Thread(target=rec.serve_forever, name="r0-receiver", daemon=True)
    thread.start()
    assert ready.wait(2.0), "the receiver did not start listening"
    return thread


# --- N1: never mkdir the trial folder ---

def test_counts_line_after_erase_trial_does_not_recreate_the_trial_folder(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*_signed_at(EPOCH_A, 1, T0), received_at=T0).accepted
    K.request_stop(paths["trial"])
    erase_trial(paths["trial"], now=T0, erasures_log=paths["erasures"])
    assert not paths["trial"].exists()
    rec.write_counts_line(now=T0)
    assert not paths["trial"].exists(), "the receiver recreated the erased trial folder"
    rec.close()
    assert not paths["trial"].exists()


def test_counts_line_after_erase_does_not_write_into_a_new_folder_at_the_same_path(tmp_path):
    """Erase, then the owner makes a fresh folder before the old receiver exits: the old run must not write there."""
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*_signed_at(EPOCH_A, 1, T0), received_at=T0).accepted
    K.request_stop(paths["trial"])
    erase_trial(paths["trial"], now=T0, erasures_log=paths["erasures"])
    paths["trial"].mkdir()
    os.chmod(paths["trial"], 0o700)
    rec.write_counts_line(now=T0)
    rec.close()
    assert sorted(os.listdir(paths["trial"])) == []
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=_at(1))
    assert rec2.handle(*_signed_at(EPOCH_A, 1, _at(1)), received_at=_at(1)).accepted
    rec2.close()


def test_replay_save_and_append_never_create_a_missing_trial_folder(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    rec.close()
    K.request_stop(paths["trial"])
    erase_trial(paths["trial"], now=T0, erasures_log=paths["erasures"])
    with pytest.raises(I.Refuse):
        R.save_replay(paths["trial"] / R.REPLAY_NAME, rec._state, rec.key, T0)
    assert not paths["trial"].exists()
    with pytest.raises(I.Refuse):
        I.append_row(paths["inbox"], {"received_at": I.fmt_utc(T0), "seq": 1}, paths["erasures"], T0)
    assert not paths["trial"].exists()


@pytest.mark.r0_loopback
def test_stop_then_erase_trial_at_once_while_serving_leaves_no_folder_and_the_next_start_works(tmp_path):
    """Bedrock N1 sequence: serve, push, r0 stop, erase-trial at once, receiver exits; then mkdir and start."""
    ensure_loopback()
    port = free_loopback_port()
    paths = make_trial(tmp_path, port=port)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    thread = _start(rec)
    try:
        status, _body, _ = http_post(BIND, port, *_signed_at(EPOCH_A, 1, T0))
        assert status == 204
        assert rec.inbox_count() == 1
        K.request_stop(paths["trial"])
        erase_trial(paths["trial"], now=T0, erasures_log=paths["erasures"])
        thread.join(5.0)
        assert not thread.is_alive()
    finally:
        if thread.is_alive():
            rec.shutdown()
            thread.join(3.0)
        rec.close()
    assert not paths["trial"].exists(), "the receiver recreated the erased trial folder"
    paths["trial"].mkdir()
    os.chmod(paths["trial"], 0o700)
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=_at(1))
    assert rec2.handle(*_signed_at(EPOCH_A, 1, _at(1)), received_at=_at(1)).accepted
    rec2.close()


# --- N3: failed append on the first push of a new epoch ---

def _fail_nth_write(monkeypatch, n: int):
    real = os.write
    seen = {"n": 0}

    def wrapped(fd, data):
        seen["n"] += 1
        if seen["n"] == n:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(fd, data)

    monkeypatch.setattr(os, "write", wrapped)
    return seen


def test_enospc_on_the_first_append_of_a_new_epoch_does_not_brick_the_next_start(tmp_path, monkeypatch):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*_signed_at(EPOCH_A, 1, _at(1)), received_at=_at(1)).accepted
    assert rec.handle(*_signed_at(EPOCH_A, 2, _at(2)), received_at=_at(2)).accepted
    raw_b, sig_b = _signed_at(EPOCH_B, 1, _at(3))
    with monkeypatch.context() as m:
        _fail_nth_write(m, 2)          # write 1 = replay.json (saved), write 2 = inbox append (disk full)
        result = rec.handle(raw_b, sig_b, received_at=_at(3))
    assert result.reason == "WRITE_FAIL"
    assert [r["epoch"] for r in inbox_rows(paths["inbox"])] == [EPOCH_A, EPOCH_A]
    rec.close()
    rec2 = R.Receiver.from_config(paths["cfg_path"], now=_at(4))
    assert rec2._state.epoch == EPOCH_B
    # Still fails closed on the stored digest: the same body is a replay, not a second row.
    assert rec2.handle(raw_b, sig_b, received_at=_at(4)).reason is not None
    assert len(inbox_rows(paths["inbox"])) == 2
    assert rec2.handle(*_signed_at(EPOCH_B, 2, _at(5)), received_at=_at(5)).accepted
    rec2.close()


def test_rollback_to_a_file_saved_before_a_newer_epoch_row_still_refuses_with_a_moving_clock(tmp_path):
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert rec.handle(*_signed_at(EPOCH_A, 1, _at(1)), received_at=_at(1)).accepted
    replay = paths["trial"] / R.REPLAY_NAME
    older = replay.read_bytes()
    assert rec.handle(*_signed_at(EPOCH_B, 1, _at(2)), received_at=_at(2)).accepted
    rec.close()
    write_owner(replay, older)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=_at(3))
    assert raised.value.word == "replay"


# --- N6: host_only_cidrs type ---

@pytest.mark.parametrize("value", [5, 1.5, True, {"192.168.56.0/28": 1}, [3232249856], [None], {}])
def test_non_list_host_only_cidrs_is_a_clean_config_refusal(tmp_path, value):
    paths = make_trial(tmp_path, extra={"host_only_cidrs": value})
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"


def test_valid_bind_never_raises_on_a_bad_cidrs_value():
    for value in (5, 1.5, True, {"a": 1}, [3232249856], [None]):
        assert R.valid_bind(BIND, cidrs=value) is False


# --- N7: trial_end read the adapter's way ---

@pytest.mark.parametrize("text", ["2026-12-2", "2026-1-02", " 2026-12-02", "2026-12-02\n", "20261202",
                                  "２０２６-12-02", "2026-12-02T00:00", "+2026-12-02"])
def test_trial_end_that_the_adapter_would_read_differently_is_refused(tmp_path, text):
    paths = make_trial(tmp_path, trial_end=text)
    with pytest.raises(R.RefuseToStart) as raised:
        R.Receiver.from_config(paths["cfg_path"], now=T0)
    assert raised.value.word == "config"



def test_trial_end_parser_agrees_with_the_adapter_reading_for_every_day_of_2026_and_2027():
    """The adapter reads the gate entry's trial_end with date.fromisoformat; the receiver's reading matches it."""
    from guppi.r0.dates import parse_trial_end
    day = date(2026, 1, 1)
    while day.year < 2028:
        text = day.isoformat()
        assert parse_trial_end(text) == date.fromisoformat(text)
        day += timedelta(days=1)
    for bad in (None, 20261202, b"2026-12-02", "2026-02-30"):
        with pytest.raises(ValueError):
            parse_trial_end(bad)
