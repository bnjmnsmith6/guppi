"""R0 payload / kill / currency boundaries (audit on main d12cd16f).  Synthetic data only; offline.

1. payload.parse_utc reads receipt times with strptime, which accepts Unicode decimal digits in the year
   (Arabic-Indic, extended Arabic-Indic, fullwidth), a lowercase ``z``, and unpadded month/day/hour/minute/second.
   dates.parse_trial_end and verify.SENT_AT_RE already require the exact ASCII form, so one text could be read as a
   receipt time here and refused elsewhere.  A samples file whose woke_at used Arabic-Indic year digits was restored
   as a wake time.
2. kill.request_stop (``r0 stop``) used Path.touch(), which follows a symlink.  When KILL was a dangling symlink,
   ``r0 stop`` created the link's target, possibly outside the trial folder, although the KILL entry already meant stop.
   When KILL was a symlink to an existing file, it changed that file's mtime.  Other R0 writes open with O_NOFOLLOW.
3. currency.is_current / restart_wake raised TypeError when a persisted samples time was timezone-naive (the adapter
   reads a woke_at / last_wall without a trailing Z through datetime.fromisoformat, which accepts naive text), and
   post_wake raised OverflowError when woke_at was within 6 minutes of datetime.max.  The adapter only catches
   ValueError when loading samples, so start() crashed on a naive last_wall.

Known limitation, not fixed here: a naive saved woke_at no longer crashes inside currency.is_current, but
adapter._explain (adapter.py) then compares the naive _woke_at with the receipt time and still raises TypeError
(still reproduced on current main f7d3ea7, after PR #58 merged).  That needs an adapter change.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox

from guppi.r0 import currency as C
from guppi.r0 import kill as K
from guppi.r0.adapter import Adapter
from guppi.r0.payload import SCHEMA, InboxParser, parse_utc

CANONICAL = "2026-11-18T20:09:00.000000Z"
PLAIN = "2026-11-18T20:09:00Z"


# --------------------------------------------------------------------------- 1. parse_utc strictness

NON_ASCII_YEARS = [
    "\u0662\u0660\u0662\u0666",  # Arabic-Indic
    "\u06f2\u06f0\u06f2\u06f6",  # Extended Arabic-Indic
    "\uff12\uff10\uff12\uff16",  # Fullwidth
]


def _year(digits: str) -> str:
    return f"{digits}-11-18T20:09:00.000000Z"


LOOSE_FORMS = (
    [_year(y) for y in NON_ASCII_YEARS]
    + [y + "-11-18T20:09:00Z" for y in NON_ASCII_YEARS]
    + ["\u0662\u0660\u06626-11-18T20:09:00Z", "2\uff10\uff12\uff16-11-18T20:09:00Z"]
    + [
        "2026-11-18T20:09:00.000000z",
        "2026-11-18T20:09:00z",
        "2026-1-18T20:09:00Z",
        "2026-11-8T20:09:00Z",
        "2026-11-18T2:09:00Z",
        "2026-11-18T20:9:00Z",
        "2026-11-18T20:09:0Z",
        "2026-1-8T2:9:0.5z",
    ]
)


@pytest.mark.parametrize("text", LOOSE_FORMS)
def test_parse_utc_refuses_non_ascii_lowercase_z_and_unpadded_fields(text):
    with pytest.raises(ValueError, match="not a UTC timestamp"):
        parse_utc(text)


@pytest.mark.parametrize("text", [CANONICAL, PLAIN, "2026-11-18T20:09:00.5Z", "2026-11-18T20:09:00.123Z",
                                  "0001-01-01T00:00:00Z", "9999-12-31T23:59:59.999999Z"])
def test_parse_utc_still_accepts_the_ascii_forms_it_accepted_before(text):
    got = parse_utc(text)
    assert got.tzinfo == timezone.utc and got.utcoffset() == timedelta(0)
    assert (got.year, got.month) == (int(text[:4]), int(text[5:7]))


def test_parse_utc_still_rejects_naive_offsets_and_bad_dates():
    for text in ("2026-11-18T20:09:00", "2026-11-18T14:09:00-06:00", "2026-11-18T20:09:00+00:00", "",
                 "2026-02-30T00:00:00Z", "0000-01-01T00:00:00Z", "2026-11-18T20:09:00.1234567Z",
                 CANONICAL + "\n", " " + CANONICAL):
        with pytest.raises(ValueError):
            parse_utc(text)
    for bad in (None, 20261118, CANONICAL.encode()):
        with pytest.raises(TypeError):
            parse_utc(bad)


@pytest.mark.parametrize("text", LOOSE_FORMS)
def test_inbox_parser_gives_no_claim_for_a_loose_received_at(text):
    body = json.dumps({"schema": SCHEMA, "state": "playing", "received_at": text}).encode("ascii")
    with pytest.raises(ValueError):
        InboxParser().parse(body)


def _rig(tmp_path, samples=None, rows=None, now=T0):
    trial = tmp_path / "trial"
    trial.mkdir(parents=True, exist_ok=True)
    write_inbox(trial, rows if rows is not None else [inbox_row("playing", T0)])
    if samples is not None:
        path = trial / "clock-samples.json"
        path.write_text(json.dumps(samples))
        path.chmod(0o600)
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(now)
    return Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate), clock, trial


@pytest.mark.parametrize("digits", NON_ASCII_YEARS)
def test_samples_woke_at_with_non_ascii_year_digits_is_not_restored(tmp_path, digits):
    adapter, _, _ = _rig(tmp_path, {"woke_at": _year(digits).replace("20:09", "20:08")})
    try:
        adapter.start()
        # Not restored as the (loose) saved time; an unreadable wake time fails closed to the unknown-sleep cut-off.
        assert adapter._woke_at == T0 - C.SLEEP_JUMP + timedelta(microseconds=1)
    finally:
        adapter.close()


def test_samples_woke_at_in_ascii_is_still_restored(tmp_path):
    adapter, _, _ = _rig(tmp_path, {"woke_at": "2026-11-18T20:08:00.000000Z"})
    try:
        adapter.start()
        assert adapter._woke_at == T0 - timedelta(minutes=1)
    finally:
        adapter.close()


# --------------------------------------------------------------------------- 2. request_stop and symlinks

def test_r0_stop_does_not_create_the_target_of_a_dangling_kill_symlink(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (trial / "KILL").symlink_to(outside / "created-by-stop")
    assert K.is_killed(trial) is True
    K.request_stop(trial)
    assert not (outside / "created-by-stop").exists()
    assert sorted(os.listdir(outside)) == []
    assert (trial / "KILL").is_symlink()
    assert K.is_killed(trial) is True


def test_r0_stop_does_not_create_a_dangling_kill_symlink_target_inside_the_trial(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    (trial / "KILL").symlink_to("gone")
    K.request_stop(trial)
    assert sorted(os.listdir(trial)) == ["KILL"]
    assert K.is_killed(trial) is True


def test_r0_stop_does_not_touch_the_file_a_kill_symlink_points_to(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("keep")
    os.utime(outside, (1_000_000, 1_000_000))
    (trial / "KILL").symlink_to(outside)
    K.request_stop(str(trial))
    assert outside.read_text() == "keep"
    assert outside.stat().st_mtime == 1_000_000
    assert K.is_killed(trial) is True


def test_r0_stop_with_a_kill_symlink_loop_does_not_raise(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    (trial / "KILL").symlink_to("KILL")
    K.request_stop(trial)
    assert K.is_killed(trial) is True


def test_r0_stop_still_creates_an_empty_kill_file_and_is_idempotent(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    assert K.is_killed(trial) is False
    K.request_stop(trial)
    kill = trial / "KILL"
    assert kill.is_file() and not kill.is_symlink() and kill.read_bytes() == b""
    K.request_stop(str(trial))
    assert kill.read_bytes() == b""
    assert K.is_killed(trial) is True
    assert K.status_answer(trial) == K.STOPPED_ANSWER


KILL_ENTRIES_PRESENT = ["file", "directory"]


def _text(path: Path) -> str | None:
    """File contents, or None when the entry is not a readable regular file."""
    try:
        return path.read_text()
    except OSError:
        return None


@pytest.mark.parametrize("how", KILL_ENTRIES_PRESENT)
def test_r0_stop_leaves_an_existing_kill_entry_in_place(tmp_path, how):
    trial = tmp_path / "trial"
    trial.mkdir()
    target = trial / "KILL"
    if how == "directory":
        target.mkdir()
    else:
        target.write_text("stop")
    K.request_stop(trial)
    assert os.path.lexists(target)
    assert _text(target) == ("stop" if how == "file" else None)
    assert K.is_killed(trial) is True


def test_r0_stop_still_errors_when_the_trial_folder_is_missing_or_not_a_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        K.request_stop(tmp_path / "missing")
    assert not (tmp_path / "missing").exists()
    plain = tmp_path / "plain"
    plain.write_text("x")
    with pytest.raises(OSError):
        K.request_stop(plain)


# --------------------------------------------------------------------------- 3. currency with naive / extreme times

NAIVE = datetime(2026, 11, 18, 20, 8, 0)


def test_is_current_is_false_when_the_sleep_time_is_naive():
    assert C.is_current(T0, T0, NAIVE) is False


def test_is_current_is_false_when_receipt_or_now_is_naive():
    assert C.is_current(NAIVE, T0, None) is False
    assert C.is_current(T0, NAIVE, None) is False


def test_is_current_keeps_its_answers_for_aware_times():
    assert C.is_current(T0, T0, None) is True
    assert C.is_current(T0, T0 + timedelta(minutes=13), None) is False
    assert C.is_current(T0, T0 - timedelta(seconds=1), None) is False
    assert C.is_current(T0, T0, T0 + timedelta(seconds=1)) is False
    assert C.is_current(T0, T0, T0) is True
    assert C.is_current(None, T0, NAIVE) is False


def test_restart_wake_treats_a_naive_saved_wall_time_as_an_unknown_sleep():
    # Fail closed: assume the shortest sleep, as for an unknown monotonic clock.
    assert C.restart_wake(NAIVE, 1.0, T0, 2.0) == T0 - C.SLEEP_JUMP + timedelta(microseconds=1)
    with pytest.raises(ValueError):
        C.restart_wake(T0, 1.0, NAIVE, 2.0)


def test_restart_wake_keeps_its_answers_for_aware_times():
    assert C.restart_wake(T0, 1000.0, T0 + timedelta(minutes=10), 1600.0) is None
    now = T0 + timedelta(minutes=10)
    assert C.restart_wake(T0, None, now, 5.0) == now - C.SLEEP_JUMP + timedelta(microseconds=1)
    assert C.restart_wake(T0, 1.0, T0 + timedelta(seconds=30), 31.0) is None


def test_post_wake_is_false_instead_of_overflowing_near_datetime_max():
    top = datetime.max.replace(tzinfo=timezone.utc)
    assert C.post_wake(top, top) is False
    assert C.post_wake(top, top - timedelta(minutes=1)) is False
    assert C.post_wake(top, top - timedelta(minutes=6)) is True
    assert C.post_wake(NAIVE, T0) is False
    assert C.post_wake(T0, NAIVE) is False


def test_sleep_between_skips_pairs_it_cannot_compare():
    assert C.sleep_between([(NAIVE, 0.0), (T0 + timedelta(seconds=90), 1.0)]) is None
    assert C.sleep_between([(T0, 0.0), (T0 + timedelta(seconds=90), float("inf"))]) is None
    assert C.sleep_between([(T0, 0.0), (T0 + timedelta(seconds=90), float("nan"))]) is None
    slept = [(T0, 0.0), (T0 + timedelta(seconds=90), 1.0)]
    assert C.sleep_between(slept) == T0 + timedelta(seconds=90)


def test_adapter_start_survives_a_naive_saved_last_wall(tmp_path):
    # A reading from 20:04 with the last sample at 20:00 and the clock at 20:09: the sleep boundary is unknown
    # because last_wall is naive, so the stale reading must not be shown (fail closed).
    adapter, _, _ = _rig(tmp_path, {"last_wall": "2026-11-18T20:00:00", "last_mono": 1.0},
                         rows=[inbox_row("playing", T0 - timedelta(minutes=5))])
    try:
        adapter.start()
        texts = [line.text for line in adapter.answer().lines]
    finally:
        adapter.close()
    assert texts[0].startswith("no current reading")


def test_adapter_keeps_a_saved_aware_wake_when_last_wall_is_naive(tmp_path):
    adapter, _, _ = _rig(tmp_path, {"woke_at": "2026-11-18T20:08:00.000000Z", "last_wall": "2026-11-18T20:00:00"})
    try:
        adapter.start()
        # The saved aware wake (20:08) is kept, and the unknown sleep from the naive last_wall moves the cut-off
        # 1 us later (20:08:00.000001).
        assert adapter._woke_at == T0 - timedelta(minutes=1) + timedelta(microseconds=1)
        texts = [line.text for line in adapter.answer().lines]
    finally:
        adapter.close()
    assert texts


# --------------------------------------------------------------------------- mutation-tightening pins

def test_r0_stop_creates_the_kill_file_with_the_same_mode_as_before(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    K.request_stop(trial)
    reference = tmp_path / "reference"
    fd = os.open(reference, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)  # the mode Path.touch() used
    os.close(fd)
    assert (trial / "KILL").stat().st_mode & 0o777 == reference.stat().st_mode & 0o777


def test_sleep_between_keeps_looking_after_a_pair_it_cannot_compare():
    samples = [(NAIVE, 0.0), (T0, 1.0), (T0 + timedelta(seconds=90), 2.0)]
    assert C.sleep_between(samples) == T0 + timedelta(seconds=90)


def test_sleep_between_counts_exactly_sixty_seconds_as_a_sleep():
    assert C.sleep_between([(T0, 10.0), (T0 + timedelta(seconds=60), 10.0)]) == T0 + timedelta(seconds=60)
    assert C.sleep_between([(T0, 10.0), (T0 + timedelta(seconds=59), 10.0)]) is None


def test_is_current_is_true_at_exactly_twelve_minutes():
    from guppi.r0 import defaults as D
    assert C.is_current(T0, T0 + D.CURRENT_FOR, None) is True
    assert C.is_current(T0, T0 + D.CURRENT_FOR + timedelta(microseconds=1), None) is False


def test_restart_wake_counts_an_exact_sixty_second_gap_after_a_reboot():
    now = T0 + timedelta(seconds=60)
    assert C.restart_wake(T0, 50_000.0, now, 5.0) == now - C.SLEEP_JUMP + timedelta(microseconds=1)
    assert C.restart_wake(T0, None, now, 5.0) == now - C.SLEEP_JUMP + timedelta(microseconds=1)
    assert C.restart_wake(T0, None, T0 + timedelta(seconds=59), 5.0) is None


def test_restart_wake_equal_monotonic_with_a_long_gap_is_the_same_boot():
    # Same boot, monotonic unchanged, wall moved 10 minutes: 10 minutes of sleep, cut-off at last_wall + 1 us.
    now = T0 + timedelta(minutes=10)
    assert C.restart_wake(T0, 1000.0, now, 1000.0) == T0 + timedelta(microseconds=1)


# --------------------------------------------------------------------------- 4. restart sleep boundary fails closed
# GUPPI Auditor report 2026-12-22-12: after a restart, a reading from 20:04 (clock 20:09, last sample 20:00) must
# not be shown as current when a saved clock value is malformed.

_AWARE_WALL = "2026-11-18T20:00:00.000000Z"
_STALE = T0 - timedelta(minutes=5)
_UNKNOWN_CUTOFF = T0 - C.SLEEP_JUMP + timedelta(microseconds=1)

BAD_SAVED_CLOCKS = {
    "aware last_wall (control)": {"last_wall": _AWARE_WALL},
    "naive last_wall": {"last_wall": _AWARE_WALL[:19]},
    "arabic-year woke_at + aware last_wall": {"woke_at": "\u0662\u0660\u0662\u0666-11-18T19:00:00Z",
                                              "last_wall": _AWARE_WALL},
    "lowercase-z woke_at + aware last_wall": {"woke_at": "2026-11-18T19:00:00z", "last_wall": _AWARE_WALL},
    "unpadded woke_at + aware last_wall": {"woke_at": "2026-11-18T19:0:00Z", "last_wall": _AWARE_WALL},
    "garbage woke_at + aware last_wall": {"woke_at": "garbage", "last_wall": _AWARE_WALL},
}


def _answer(adapter):
    return adapter.answer().lines[0].text


@pytest.mark.parametrize("case", list(BAD_SAVED_CLOCKS))
def test_stale_reading_is_not_current_after_restart_with_a_bad_saved_clock(tmp_path, case):
    adapter, _, trial = _rig(tmp_path, BAD_SAVED_CLOCKS[case], rows=[inbox_row("playing", _STALE)])
    try:
        adapter.start()
        first = _answer(adapter)
        second = _answer(adapter)
        woke = adapter._woke_at
    finally:
        adapter.close()
    assert first.startswith("no current reading"), first
    assert second.startswith("no current reading"), second
    assert woke == _UNKNOWN_CUTOFF
    saved = json.loads((trial / "clock-samples.json").read_text())
    assert saved["woke_at"] == "2026-11-18T20:08:00.000001Z"   # the sleep boundary is kept, not erased


UNREADABLE_WAKES = {
    "naive woke_at only": {"woke_at": "2026-11-18T20:00:00"},
    "naive woke_at + aware last_wall": {"woke_at": "2026-11-18T20:00:00", "last_wall": _AWARE_WALL},
    "arabic-year woke_at only": {"woke_at": "\u0662\u0660\u0662\u0666-11-18T19:00:00Z"},
    "garbage woke_at only": {"woke_at": "garbage"},
    "non-string woke_at only": {"woke_at": [1]},
}


@pytest.mark.parametrize("case", list(UNREADABLE_WAKES))
def test_an_unreadable_saved_wake_fails_closed_without_crashing(tmp_path, case):
    adapter, _, _ = _rig(tmp_path, UNREADABLE_WAKES[case], rows=[inbox_row("playing", _STALE)])
    try:
        adapter.start()
        text = _answer(adapter)
    finally:
        adapter.close()
    assert text.startswith("no current reading"), text


def test_a_reading_after_the_unknown_sleep_cutoff_is_still_current(tmp_path):
    # Fail closed does not hide everything: a reading taken after the assumed wake is still shown.
    adapter, _, _ = _rig(tmp_path, {"woke_at": "garbage"}, rows=[inbox_row("playing", T0 - timedelta(seconds=30))])
    try:
        adapter.start()
        text = _answer(adapter)
    finally:
        adapter.close()
    assert text.startswith('HA still reports "playing"'), text


def test_a_valid_saved_wake_is_restored_unchanged_with_an_offset_form(tmp_path):
    adapter, _, _ = _rig(tmp_path, {"woke_at": "2026-11-18T14:08:00-06:00"})
    try:
        adapter.start()
        assert adapter._woke_at == T0 - timedelta(minutes=1)
    finally:
        adapter.close()


# --------------------------------------------------------------------------- 5. r0 stop races and fd leaks

def _race_after_check(monkeypatch, trial: Path, plant) -> None:
    """Make an entry named KILL appear right after request_stop's lstat check found none."""
    real = os.lstat
    target = str(trial / "KILL")
    state = {"done": False}

    def fake(path, *args, **kwargs):
        if not state["done"] and os.fspath(path) == target:
            state["done"] = True
            plant()
            raise FileNotFoundError(target)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(K.os, "lstat", fake)


RACE_KINDS = ["dangling", "link-to-file", "file", "directory", "fifo"]


def _plant(kind, kill: Path, outside: Path):
    def plant():
        if kind == "dangling":
            kill.symlink_to(outside / "created-by-stop")
        elif kind == "link-to-file":
            (outside / "keep.txt").write_text("keep")
            kill.symlink_to(outside / "keep.txt")
        elif kind == "file":
            kill.write_text("stop")
        elif kind == "directory":
            kill.mkdir()
        else:
            os.mkfifo(kill)
    return plant


@pytest.mark.parametrize("kind", RACE_KINDS)
def test_r0_stop_is_safe_when_a_kill_entry_appears_after_the_check(tmp_path, monkeypatch, kind):
    trial = tmp_path / "trial"
    trial.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    kill = trial / "KILL"
    _race_after_check(monkeypatch, trial, _plant(kind, kill, outside))
    K.request_stop(trial)   # must not raise: the entry that appeared already means stop
    monkeypatch.undo()
    assert sorted(os.listdir(outside)) == ([] if kind != "link-to-file" else ["keep.txt"])
    if kind == "link-to-file":
        assert (outside / "keep.txt").read_text() == "keep"
    assert kill.is_symlink() == kind.startswith("dangling") or kind == "link-to-file"
    if kind == "file":
        assert kill.read_text() == "stop"
    assert K.is_killed(trial) is True


def _open_fds() -> int:
    return len(os.listdir("/proc/self/fd"))


def test_r0_stop_does_not_leak_file_descriptors(tmp_path):
    trials = []
    for i in range(20):
        t = tmp_path / f"t{i}"
        t.mkdir()
        trials.append(t)
    before = _open_fds()
    for t in trials:
        K.request_stop(t)
        K.request_stop(t)   # already present: returns at the check
    assert _open_fds() == before


def test_r0_stop_race_does_not_leak_file_descriptors(tmp_path, monkeypatch):
    trial = tmp_path / "trial"
    trial.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    before = _open_fds()
    _race_after_check(monkeypatch, trial, _plant("file", trial / "KILL", outside))
    K.request_stop(trial)
    monkeypatch.undo()
    assert _open_fds() == before
