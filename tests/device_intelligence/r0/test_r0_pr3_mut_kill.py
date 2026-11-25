"""Test-only operator-mutation pins for R0-PR3.  No product-src changes.

These assert observable behavior that earlier unique mutants survived:
currency and erase boundaries, expiry accounting, lock/error paths,
ingest clock restore, and a few display/load helpers.  Authorizes nothing
live.  Fixture exception only; never writes the live gate.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from datetime import date, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo

import pytest

from guppi.r0 import currency as C
from guppi.r0 import defaults as D
from guppi.r0 import inbox as I
from guppi.r0 import kill as K
from guppi.r0 import receiver as R
from guppi.r0.adapter import (
    ERASED_ANSWER,
    Adapter,
    AdapterRefused,
    TrialExpired,
    _aware,
    _second_epoch_dropped,
    _write_ingested,
)
from guppi.r0.exception_check import OwnerExceptionError, load_entry, load_gate
from guppi.r0.payload import SCHEMA, InboxParser, parse_utc
from r0_adapter_util import DualClock, T0, _entry, fixture_gate, inbox_row, write_inbox

CHICAGO = ZoneInfo("America/Chicago")


def _tids(expl):
    return [line.template for line in expl.lines]


def _adapter(tmp_path, rows, *, now=None, clock=None, entry=None, start=True, **gate_extra):
    trial = tmp_path / "trial"
    trial.mkdir(parents=True, exist_ok=True)
    write_inbox(trial, rows)
    gate = fixture_gate(tmp_path / "gate.json", entry=entry, **gate_extra)
    clock = clock or DualClock(now or T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    if start:
        adapter.start()
    return adapter, clock, trial


def _last_erase(trial):
    lines = [json.loads(ln) for ln in (Path.home() / "guppi-r0" / "erasures.log").read_text().splitlines() if ln.strip()]
    erases = [ln for ln in lines if ln.get("kind") == "erase"]
    assert erases, "expected at least one counts-only erase line"
    return erases[-1]


# --------------------------------------------------------------------------- currency and sleep boundaries


def test_a_reading_is_still_current_at_exactly_twelve_minutes_but_not_a_second_later():
    assert C.is_current(T0, T0 + D.CURRENT_FOR, None) is True
    assert C.is_current(T0, T0 + D.CURRENT_FOR + timedelta(seconds=1), None) is False


def test_exactly_sixty_seconds_of_wall_beyond_monotonic_is_a_sleep():
    samples = [(T0, 1_000_000.0), (T0 + timedelta(seconds=60), 1_000_000.0)]
    assert C.sleep_between(samples) == T0 + timedelta(seconds=60)
    almost = [(T0, 1_000_000.0), (T0 + timedelta(seconds=59), 1_000_000.0)]
    assert C.sleep_between(almost) is None


# --------------------------------------------------------------------------- entry, aware, parse, load_entry


def test_answer_refuses_a_naive_datetime(tmp_path):
    adapter, _, _ = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    with pytest.raises(ValueError, match="timezone-aware"):
        adapter.answer(now=datetime(2026, 11, 18, 20, 9, 0))
    with pytest.raises(ValueError, match="timezone-aware"):
        _aware(datetime(2026, 11, 18, 20, 9, 0))


def test_answer_still_works_on_the_expires_on_date(tmp_path):
    """today == expires_on is still valid; the next Chicago day is refused (not yet erased)."""
    on_expiry = datetime(2026, 12, 2, 12, 0, tzinfo=CHICAGO)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    clock.set(on_expiry)
    expl = adapter.answer()
    assert "OBS_R0_MEDIA" in _tids(expl) or "UNK_R0_NO_CURRENT" in _tids(expl)
    assert (trial / "r0-kernel.sqlite").exists()
    next_day = datetime(2026, 12, 3, 12, 0, tzinfo=CHICAGO)
    clock.set(next_day)
    with pytest.raises(AdapterRefused):
        adapter.answer()
    assert (trial / "r0-kernel.sqlite").exists()


def test_parse_utc_rejects_a_non_timestamp():
    with pytest.raises(ValueError, match="not a UTC timestamp"):
        parse_utc("yesterday")


def test_declared_version_of_a_non_object_is_none_and_a_missing_schema_falls_back():
    parser = InboxParser()
    assert parser.declared_version(b"[1, 2]") is None
    assert parser.declared_version(b'"playing"') is None
    stamp = T0.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    assert parser.declared_version(json.dumps({"state": "playing", "received_at": stamp}).encode()) == SCHEMA


def test_load_entry_returns_an_expired_entry_but_still_raises_on_any_other_defect(tmp_path):
    today = date(2026, 12, 10)
    expired = _entry(trial_end="2026-12-02", expires_on="2026-12-02")
    gate_path = fixture_gate(tmp_path / "ok.json", entry=expired)
    got = load_entry(load_gate(gate_path), today)
    assert got["expires_on"] == "2026-12-02"

    bad = dict(expired, source_id="not-the-exception")
    bad_path = fixture_gate(tmp_path / "bad.json", entry=bad)
    with pytest.raises(OwnerExceptionError):
        load_entry(load_gate(bad_path), today)


# --------------------------------------------------------------------------- init, close, open, start mkdir, lock


def test_a_new_adapter_has_no_entry_and_close_is_idempotent(tmp_path):
    adapter, _, _ = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0, start=False)
    assert adapter._entry is None
    assert adapter._kernel is None
    adapter.close()
    adapter.close()
    assert adapter._kernel is None
    adapter.start()
    assert adapter._kernel is not None
    same = adapter._kernel
    adapter._open_kernel()
    assert adapter._kernel is same
    adapter.close()
    assert adapter._kernel is None


def test_start_creates_a_missing_trial_dir(tmp_path):
    trial = tmp_path / "missing" / "trial"
    assert not trial.exists()
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    assert trial.is_dir()
    adapter.close()


def test_trial_lock_returns_false_when_held_and_true_when_free(tmp_path):
    adapter, _, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    assert adapter._with_trial_lock(lambda: None) is True
    with R.trial_lock(trial):
        assert adapter._with_trial_lock(lambda: None) is False


def test_a_non_lock_refuse_to_start_from_trial_lock_is_raised(tmp_path, monkeypatch):
    adapter, _, _ = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)

    def boom(*_a, **_k):
        raise R.RefuseToStart("bind")

    monkeypatch.setattr(R, "trial_lock", boom)
    with pytest.raises(R.RefuseToStart) as raised:
        adapter._with_trial_lock(lambda: None)
    assert raised.value.word == "bind"


# --------------------------------------------------------------------------- expiry accounting and kernel close


def test_expiry_erase_line_counts_inbox_receipts_and_db(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    inbox_size = (trial / "inbox.jsonl").stat().st_size
    receipts_size = (trial / "ingested-receipts.json").stat().st_size
    db_size = (trial / "r0-kernel.sqlite").stat().st_size
    samples_size = (trial / "clock-samples.json").stat().st_size
    later = datetime(2026, 12, 10, 18, 0, tzinfo=CHICAGO)
    clock.set(later)
    with pytest.raises(TrialExpired) as raised:
        adapter.answer()
    assert ERASED_ANSWER in str(raised.value)
    assert adapter._kernel is None
    last = _last_erase(trial)
    assert last["files_removed"] == 4
    assert last["records_removed"] == 2
    # answer() samples once more before the purge, so the samples file may
    # grow after the pre-erase size is measured.
    assert last["bytes"] >= inbox_size + receipts_size + db_size + samples_size
    assert not (trial / "clock-samples.json").exists()
    # 18:00 CT on 10 Dec is 00:00 UTC on the 11th; the erase line is date-only.
    assert last["ts"] == "2026-12-11"
    assert "playing" not in (Path.home() / "guppi-r0" / "erasures.log").read_text()


def test_expiry_purge_counts_a_still_present_fresh_inbox(tmp_path):
    """When I.purge keeps a fresh row, leftover inbox unlink still counts the file."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    later = datetime(2026, 12, 10, 18, 0, tzinfo=CHICAGO)
    fresh = later - timedelta(hours=1)
    write_inbox(trial, [inbox_row("paused", fresh, seq=2)])
    inbox_size = (trial / "inbox.jsonl").stat().st_size
    receipts_size = (trial / "ingested-receipts.json").stat().st_size
    db_size = (trial / "r0-kernel.sqlite").stat().st_size
    samples_size = (trial / "clock-samples.json").stat().st_size
    clock.set(later)
    adapter._purge_expired(later)
    assert adapter._kernel is None
    assert not (trial / "inbox.jsonl").exists()
    assert not (trial / "ingested-receipts.json").exists()
    assert not (trial / "r0-kernel.sqlite").exists()
    assert not (trial / "clock-samples.json").exists()
    last = _last_erase(trial)
    assert last["files_removed"] == 4
    assert last["records_removed"] == 1
    assert last["bytes"] == inbox_size + receipts_size + db_size + samples_size


# --------------------------------------------------------------------------- ingest, answer-without-start, samples, second epoch


def test_ingest_does_not_move_the_injected_clock_after_a_row_at_a_different_time(tmp_path):
    start_at = T0 + timedelta(minutes=5)
    clock = DualClock(start_at)
    adapter, clock, trial = _adapter(
        tmp_path, [inbox_row("playing", T0)], clock=clock, now=start_at,
    )
    assert clock.wall == start_at


def test_answer_without_start_still_starts_and_a_kill_file_is_honored(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0, start=False)
    expl = adapter.answer(now=T0 + timedelta(seconds=10))
    assert "OBS_R0_MEDIA" in _tids(expl)
    adapter.close()

    adapter2, clock, trial = _adapter(
        tmp_path / "killed", [inbox_row("playing", T0)], now=T0, start=False,
    )
    (trial / "KILL").touch()
    assert adapter2.answer(now=T0 + timedelta(seconds=10)) == K.STOPPED_ANSWER


def test_a_malformed_row_is_recorded_in_receipts_and_not_answered_as_playing(tmp_path):
    bad_at = T0
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("!!!", bad_at)], now=T0)
    receipts = json.loads((trial / "ingested-receipts.json").read_text())
    assert bad_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ") in receipts
    expl = adapter.answer(now=T0 + timedelta(seconds=10))
    assert "OBS_R0_MEDIA" not in _tids(expl)


def test_ingest_refuses_when_receipts_become_a_symlink_after_start(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    receipts = trial / "ingested-receipts.json"
    receipts.unlink()
    outside = tmp_path / "outside.json"
    outside.write_text('["keep"]')
    receipts.symlink_to(outside)
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("paused", T0 + timedelta(seconds=5), seq=2)])
    with pytest.raises(AdapterRefused, match="ingested-receipts"):
        adapter._ingest()
    assert outside.read_text() == '["keep"]'


def test_write_ingested_does_not_follow_a_symlink(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text('["keep"]')
    path = trial / "ingested-receipts.json"
    path.symlink_to(outside)
    with pytest.raises(I.Refuse):
        _write_ingested(trial, {"x"})
    assert outside.read_text() == '["keep"]'


def test_restart_treats_an_exact_sixty_second_wall_gap_in_saved_samples_as_a_sleep(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.close()
    later = T0 + timedelta(seconds=60)
    clock.set(later)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    restarted.start()
    # Re-check 3: the cut-off is the latest instant a reading could predate the 60 s sleep
    # (max(now - sleep, last sample) + 1 us), not the restart instant.
    assert T0 < restarted._woke_at <= later
    assert restarted._woke_at == T0 + timedelta(microseconds=1)
    expl = restarted.answer(now=later + timedelta(seconds=1))
    # pre-sleep playing is not current
    assert "UNK_R0_NO_CURRENT" in _tids(expl)


def test_second_epoch_is_not_told_for_a_non_counts_row_or_a_non_dict_dropped(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    log = trial / "receiver.log"
    log.write_text(
        json.dumps({"kind": "accept", "dropped": {"REPLAY_SECOND_EPOCH": 1}}) + "\n"
        + json.dumps({"kind": "counts", "dropped": 3, "accepted": 1}) + "\n"
    )
    log.chmod(0o600)
    assert _second_epoch_dropped(trial) is False
    expl = adapter.answer(now=T0 + timedelta(seconds=10))
    assert "NOTE_R0_SECOND_EPOCH" not in _tids(expl)


def test_an_unreadable_receiver_log_is_not_a_second_epoch(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    log = trial / "receiver.log"
    if log.exists():
        log.unlink()
    os.mkfifo(log)
    os.chmod(log, 0o600)
    assert _second_epoch_dropped(trial) is False
    expl = adapter.answer(now=T0 + timedelta(seconds=10))
    assert "NOTE_R0_SECOND_EPOCH" not in _tids(expl)
    os.unlink(log)


def test_two_suggests_inferences_carry_only_one_rule_of_thumb_note(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    expl = adapter.answer(now=T0 + timedelta(seconds=10))
    notes = [t for t in _tids(expl) if t == "NOTE_RULE_OF_THUMB"]
    assert len(notes) <= 1


def test_ingest_raises_adapter_refused_when_writing_receipts_refuses(tmp_path, monkeypatch):
    adapter, _, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)

    def boom(*_a, **_k):
        raise I.Refuse("receipts")

    monkeypatch.setattr("guppi.r0.adapter._write_ingested", boom)
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("paused", T0 + timedelta(seconds=5), seq=2)])
    with pytest.raises(AdapterRefused, match="ingested-receipts"):
        adapter._ingest()


def test_ingest_does_not_restore_the_clock_when_there_are_no_samples(tmp_path):
    start_at = T0 + timedelta(minutes=5)
    adapter, clock, trial = _adapter(
        tmp_path, [inbox_row("playing", T0)], clock=DualClock(start_at), now=start_at,
    )
    adapter._samples.clear()
    clock.set(start_at)
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("paused", T0 + timedelta(minutes=1), seq=2)])
    adapter._ingest()
    # Production code must not move the injected test clock.
    assert clock.wall == start_at


def test_load_samples_ignores_a_json_array_and_restores_a_string_woke_at(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.close()
    samples = trial / "clock-samples.json"
    samples.write_text("[1, 2, 3]\n")
    samples.chmod(0o600)
    clock.set(T0)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    restarted._load_samples()
    assert restarted._woke_at is None

    woke = T0 + timedelta(seconds=30)
    payload = {"woke_at": woke.strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "last_wall": T0.strftime("%Y-%m-%dT%H:%M:%S.%fZ")}
    samples.write_text(json.dumps(payload) + "\n")
    samples.chmod(0o600)
    clock.set(T0 + timedelta(seconds=40))  # 40s after last_wall: not a 60s sleep
    again = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    again._load_samples()
    assert again._woke_at == woke


def test_persist_samples_does_not_follow_a_symlink(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    path = trial / "clock-samples.json"
    path.unlink()
    outside = tmp_path / "outside-samples.json"
    outside.write_text('{"keep": true}\n')
    path.symlink_to(outside)
    adapter._sample()  # persist must refuse and leave the outside file alone
    assert outside.read_text() == '{"keep": true}\n'


def test_a_list_inbox_is_treated_as_no_rows_when_explain_cannot_read_it(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0, flags=("CLOCK_AHEAD",))], now=T0)
    inbox = trial / "inbox.jsonl"
    inbox.unlink()
    os.mkfifo(inbox)
    os.chmod(inbox, 0o600)
    expl = adapter.answer(now=T0 + timedelta(seconds=10))
    # FIFO inbox is unreadable; carried flags from the file must not appear, but a current playing can still show.
    assert all("clock ahead" not in (getattr(line, "text", "") or "") for line in expl.lines)
    os.unlink(inbox)


# --------------------------------------------------------------------------- Bedrock-rejected equivalents (must be killed)


class _OffsetLess(tzinfo):
    """A tzinfo that is present but reports no offset."""

    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "offset-less"


def test_aware_rejects_an_offset_less_tzinfo_with_value_error():
    """_aware must raise ValueError (not TypeError) when tzinfo.utcoffset is None."""
    now = datetime(2026, 11, 18, 20, 9, 0, tzinfo=_OffsetLess())
    with pytest.raises(ValueError, match="timezone-aware"):
        _aware(now)


def test_persist_samples_refuses_a_fifo(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    path = trial / "clock-samples.json"
    path.unlink()
    os.mkfifo(path)
    os.chmod(path, 0o600)
    adapter._sample()  # must refuse, not write a regular file over the FIFO
    assert path.is_fifo()
    os.unlink(path)


def test_purge_writes_an_erase_line_when_only_receipts_are_removed(tmp_path):
    """An And instead of Or in the erase-line guard would skip this write."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.close()
    (trial / "inbox.jsonl").unlink()
    for name in ("r0-kernel.sqlite", "r0-kernel.sqlite-wal", "r0-kernel.sqlite-shm", "clock-samples.json"):
        path = trial / name
        if path.exists():
            path.unlink()
    receipts = trial / "ingested-receipts.json"
    assert receipts.is_file()
    later = datetime(2026, 12, 10, 18, 0, tzinfo=CHICAGO)
    adapter._purge_expired(later)
    assert not receipts.exists()
    last = _last_erase(trial)
    assert last["files_removed"] >= 1
    assert last["bytes"] >= 1


# --------------------------------------------------------------------------- re-check 3 test-only pins (#35 fix round 3)
# Pins for unique mutants that survived the fix-round-3 run at 0099246 in code
# this round added: restart_wake, the erase stop marker, erase-trial refusals
# and its counts.  Test-only; no product-src change.

from guppi.r0 import erase as E  # noqa: E402
from guppi.r0.erase import EraseTrialError, EraseTrialFailed, erase_trial  # noqa: E402

_RW_T = datetime(2026, 11, 18, 20, 0, 0, tzinfo=ZoneInfo("UTC"))


def test_rc3_restart_wake_same_boot_long_gap_without_sleep_is_none():
    # 10 min down, monotonic moved 10 min: no sleep, so no cut-off at all.
    assert C.restart_wake(_RW_T, 1000.0, _RW_T + timedelta(minutes=10), 1600.0) is None


def test_rc3_restart_wake_same_boot_equal_monotonic_counts_as_same_boot():
    # monotonic unchanged and wall moved only 30 s: under the jump, no cut-off.
    assert C.restart_wake(_RW_T, 1000.0, _RW_T + timedelta(seconds=30), 1000.0) is None


def test_rc3_restart_wake_short_gap_after_a_reboot_is_none():
    # A reboot (monotonic went back) 30 s after the last sample cannot hide a 60 s sleep.
    assert C.restart_wake(_RW_T, 50_000.0, _RW_T + timedelta(seconds=30), 5.0) is None


def test_rc3_restart_wake_after_a_reboot_cuts_at_now_minus_the_jump():
    now = _RW_T + timedelta(minutes=10)
    assert C.restart_wake(_RW_T, 50_000.0, now, 5.0) == now - C.SLEEP_JUMP + timedelta(microseconds=1)
    assert C.restart_wake(_RW_T, None, now, 5.0) == now - C.SLEEP_JUMP + timedelta(microseconds=1)


def test_rc3_restart_wake_same_boot_real_sleep_cuts_at_now_minus_the_sleep():
    now = _RW_T + timedelta(minutes=10)
    # 9 min of the 10 were sleep.
    assert C.restart_wake(_RW_T, 1000.0, now, 1060.0) == now - timedelta(minutes=9) + timedelta(microseconds=1)


def test_rc3_is_erased_fails_closed_when_the_marker_check_errors(tmp_path, monkeypatch):
    trial = tmp_path / "trial"
    trial.mkdir()
    real = E.os.lstat

    def denied(path, *a, **k):
        if str(path).endswith(E.TOMBSTONE_SUFFIX):
            raise PermissionError(13, "denied")
        return real(path, *a, **k)

    monkeypatch.setattr(E.os, "lstat", denied)
    assert E.is_erased(trial) is True


def _killed_trial(tmp_path, files=(("a.bin", b"12345678"), ("empty.bin", b""))):
    trial = tmp_path / "trial"
    trial.mkdir()
    for name, data in files:
        (trial / name).write_bytes(data)
    K.request_stop(trial)
    return trial


def test_rc3_erase_marker_holds_the_date_and_is_owner_only(tmp_path):
    trial = _killed_trial(tmp_path)
    when = datetime(2026, 12, 2, 18, 0, tzinfo=ZoneInfo("UTC"))
    erase_trial(trial, now=when, erasures_log=tmp_path / "erasures.log")
    marker = E.tombstone_path(trial)
    assert marker.read_text() == "erased 2026-12-02\n"
    assert (marker.stat().st_mode & 0o777) == 0o600


def test_rc3_erase_marker_is_never_written_through_a_symlink(tmp_path):
    trial = _killed_trial(tmp_path)
    outside = tmp_path / "outside-target"
    E.tombstone_path(trial).symlink_to(outside)
    erase_trial(trial, now=datetime(2026, 12, 2, tzinfo=ZoneInfo("UTC")), erasures_log=tmp_path / "erasures.log")
    assert not outside.exists(), "the marker write followed a symlink"
    assert E.is_erased(trial)


def test_rc3_erase_marker_write_failure_deletes_nothing(tmp_path, monkeypatch):
    trial = _killed_trial(tmp_path)
    before = sorted(p.name for p in trial.iterdir())
    real = E.os.open

    def refuse(path, flags, *a, **k):
        if str(path).endswith(E.TOMBSTONE_SUFFIX):
            raise PermissionError(13, "denied")
        return real(path, flags, *a, **k)

    monkeypatch.setattr(E.os, "open", refuse)
    with pytest.raises(EraseTrialError):
        erase_trial(trial, now=datetime(2026, 12, 2, tzinfo=ZoneInfo("UTC")), erasures_log=tmp_path / "erasures.log")
    assert sorted(p.name for p in trial.iterdir()) == before
    assert not (tmp_path / "erasures.log").exists()


def test_rc3_erase_trial_refuses_a_regular_file_and_keeps_it(tmp_path):
    path = tmp_path / "trial"
    path.write_bytes(b"not a folder")
    with pytest.raises(EraseTrialError):
        erase_trial(path, now=datetime(2026, 12, 2, tzinfo=ZoneInfo("UTC")), erasures_log=tmp_path / "erasures.log")
    assert path.read_bytes() == b"not a folder"
    assert not E.is_erased(path)


def test_rc3_erase_trial_counts_files_records_and_bytes_exactly(tmp_path):
    trial = _killed_trial(tmp_path)
    record = erase_trial(trial, now=datetime(2026, 12, 2, tzinfo=ZoneInfo("UTC")), erasures_log=tmp_path / "erasures.log")
    # a.bin (8 bytes), empty.bin (0 bytes), KILL (0 bytes), and the folder itself.
    assert record["files_removed"] == 4
    assert record["records_removed"] == 1
    assert record["bytes"] == 8
    assert record["ts"] == "2026-12-02"


def test_rc3_erase_failure_line_has_exact_counts(tmp_path, monkeypatch):
    trial = _killed_trial(tmp_path, files=(("a.bin", b"12345678"),))
    real = E.os.rmdir

    def busy(path, *a, **k):
        raise OSError(16, "busy")

    monkeypatch.setattr(E.os, "rmdir", busy)
    log = tmp_path / "erasures.log"
    with pytest.raises(EraseTrialFailed):
        erase_trial(trial, now=datetime(2026, 12, 2, tzinfo=ZoneInfo("UTC")), erasures_log=log)
    monkeypatch.setattr(E.os, "rmdir", real)
    line = json.loads(log.read_text().splitlines()[-1])
    assert line == {"ts": "2026-12-02", "kind": "erase_failed", "files_removed": 2, "records_removed": 1, "bytes": 8}
    assert (log.stat().st_mode & 0o777) == 0o600


def test_rc3_erase_record_write_failure_is_reported_not_silent(tmp_path, monkeypatch):
    trial = _killed_trial(tmp_path)

    def refuse(*a, **k):
        raise I.Refuse("log")

    monkeypatch.setattr(E.I, "append_erase", refuse)
    with pytest.raises(EraseTrialFailed):
        erase_trial(trial, now=datetime(2026, 12, 2, tzinfo=ZoneInfo("UTC")), erasures_log=tmp_path / "erasures.log")
    assert not trial.exists()
