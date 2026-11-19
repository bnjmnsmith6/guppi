"""Red tests for Bedrock's PR #33 re-check (must-fixes 1–7, lock, AST is elsewhere).

Offline, fixture-exception only.  Never writes the live gate.  These tests are
expected to fail until the fixes land.  A passing test is not authorization.
"""
from __future__ import annotations

import os
import stat
import threading
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from guppi.awareness import timeline as tl
from guppi.kernel.contract import Status
from guppi.r0.adapter import Adapter, AdapterRefused, TrialExpired
from guppi.r0.exception_check import RESOURCE, PROPERTY, SOURCE_ID
from r0_adapter_util import (
    DualClock, T0, _entry, fixture_gate, inbox_row, write_inbox,
)

CHICAGO = ZoneInfo("America/Chicago")


def _texts(expl):
    return [line.text for line in expl.lines]


def _tids(expl):
    return [line.template for line in expl.lines]


def _adapter(tmp_path, rows, *, now=None, clock=None, entry=None, start=True, **gate_extra):
    """Build an adapter that takes today from the injected clock (no today= pin)."""
    trial = tmp_path / "trial"
    trial.mkdir(parents=True, exist_ok=True)
    write_inbox(trial, rows)
    gate = fixture_gate(tmp_path / "gate.json", entry=entry, **gate_extra)
    clock = clock or DualClock(now or T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    if start:
        adapter.start()
    return adapter, clock, trial


# --------------------------------------------------------------------------- MF1: expiry purge is real; one clock; no today pin


def test_today_is_the_chicago_date_of_the_injected_clock(tmp_path):
    wall = datetime(2026, 12, 10, 18, 0, tzinfo=CHICAGO)
    adapter, _, _ = _adapter(tmp_path, [], clock=DualClock(wall), start=False,
                             entry=_entry(recorded_on="2026-11-18",
                                          trial_end="2026-12-02",
                                          expires_on="2026-12-02"))
    assert adapter._today_date() == date(2026, 12, 10)


def test_a_valid_december_trial_is_not_refused_because_today_was_pinned(tmp_path):
    """recorded_on in December must be accepted when the injected clock is also in December."""
    # 18:00 UTC is 12:00 CT, so today is still 10 December in America/Chicago.
    wall = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)
    entry = _entry(recorded_on="2026-12-09",
                   owner_words_source="Ben's words relayed by Fixture Agent, 2026-12-09 12:00 CT",
                   trial_end="2026-12-20",
                   expires_on="2026-12-20")
    adapter, clock, trial = _adapter(
        tmp_path, [inbox_row("playing", wall)], clock=DualClock(wall), entry=entry,
    )
    expl = adapter.answer(now=wall + timedelta(minutes=1))
    assert "OBS_R0_MEDIA" in _tids(expl)
    assert (trial / "r0-kernel.sqlite").exists()


def test_expiry_purge_runs_in_december_even_when_the_entry_has_expired(tmp_path):
    """After trial_end + 7 days the DB, receipts and inbox go, even though the entry is expired.

    The clock is in December; today is not pinned to 18 November.  The reason is
    erase-due, not 'missing or invalid'.
    """
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    receipts = trial / "ingested-receipts.json"
    db = trial / "r0-kernel.sqlite"
    assert db.exists()
    assert receipts.is_file()
    adapter.close()

    # Chicago midnight of trial_end (2026-12-02) + 7 days is 2026-12-09 06:00 UTC.
    later = datetime(2026, 12, 10, 18, 0, tzinfo=CHICAGO)
    clock.set(later)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    with pytest.raises(TrialExpired) as raised:
        restarted.start()
    assert "R0 trial ended; data erased" in str(raised.value)
    assert "missing or invalid" not in str(raised.value).lower()
    assert not db.exists()
    assert not (trial / "r0-kernel.sqlite-wal").exists()
    assert not (trial / "r0-kernel.sqlite-shm").exists()
    assert not receipts.exists()
    inbox = trial / "inbox.jsonl"
    assert not inbox.exists() or not inbox.read_text().strip()


# --------------------------------------------------------------------------- Mid-run erase: refuse and purge while the adapter is already running

ERASED_ANSWER = "R0 trial ended; data erased"


def _erased_text(exc_or_result) -> str:
    if isinstance(exc_or_result, str):
        return exc_or_result
    return str(exc_or_result)


def test_erase_date_passing_mid_run_answer_purges_even_when_the_gate_has_expired(tmp_path):
    """Refuse and purge applies while running, not only at start.

    Start during a valid trial, then advance the injected clock past Chicago
    midnight of trial_end + 7 on the same Adapter instance (no close, no new
    process). The adapter must purge the kernel DB and ingested-receipts.json
    even though the gate entry is expired, and answer 'R0 trial ended; data erased'.
    """
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    db = trial / "r0-kernel.sqlite"
    receipts = trial / "ingested-receipts.json"
    assert db.exists()
    assert receipts.is_file()
    expl = adapter.answer(now=T0 + timedelta(minutes=1))
    assert "OBS_R0_MEDIA" in _tids(expl)

    # expires_on is 2026-12-02; Chicago midnight of trial_end + 7 is 2026-12-09 00:00 CT.
    later = datetime(2026, 12, 10, 18, 0, tzinfo=CHICAGO)
    clock.set(later)
    try:
        result = adapter.answer()
        text = _erased_text(result)
    except TrialExpired as exc:
        text = _erased_text(exc)
    assert ERASED_ANSWER in text
    assert "missing or invalid" not in text.lower()
    assert not db.exists()
    assert not (trial / "r0-kernel.sqlite-wal").exists()
    assert not (trial / "r0-kernel.sqlite-shm").exists()
    assert not receipts.exists()


def test_erase_date_passing_mid_run_stops_ingest_at_once(tmp_path):
    """If the erase date passes mid-run, ingest must stop at once and still purge.

    A new inbox row that arrives after the cutoff must not be ingested. The
    purge must run even though the gate entry is expired.
    """
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0, seq=1)], now=T0)
    db = trial / "r0-kernel.sqlite"
    receipts = trial / "ingested-receipts.json"
    assert db.exists()
    assert receipts.is_file()

    later = datetime(2026, 12, 10, 18, 0, tzinfo=CHICAGO)
    clock.set(later)
    write_inbox(trial, [
        inbox_row("playing", T0, seq=1),
        inbox_row("paused", later, seq=2),
    ])
    try:
        adapter._ingest()
        result = adapter.answer()
        text = _erased_text(result)
    except TrialExpired as exc:
        text = _erased_text(exc)
    assert ERASED_ANSWER in text
    assert "missing or invalid" not in text.lower()
    assert not db.exists()
    assert not (trial / "r0-kernel.sqlite-wal").exists()
    assert not (trial / "r0-kernel.sqlite-shm").exists()
    assert not receipts.exists()


def test_erase_happens_at_the_exact_chicago_midnight_of_trial_end_plus_7(tmp_path):
    """The cutoff is inclusive: Chicago midnight of trial_end + 7, not one second later."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    db = trial / "r0-kernel.sqlite"
    receipts = trial / "ingested-receipts.json"
    assert db.exists() and receipts.is_file()
    exact = datetime(2026, 12, 9, 0, 0, 0, tzinfo=CHICAGO)
    clock.set(exact)
    with pytest.raises(TrialExpired) as raised:
        adapter.answer()
    assert ERASED_ANSWER in str(raised.value)
    assert not db.exists()
    assert not receipts.exists()


# --------------------------------------------------------------------------- MF2: ingested-receipts.json hygiene and purge


def test_ingested_receipts_is_mode_600(tmp_path):
    adapter, _, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    path = trial / "ingested-receipts.json"
    assert path.is_file()
    mode = path.stat().st_mode
    assert stat.S_IMODE(mode) == 0o600


def test_ingested_receipts_refuses_a_symlink_and_does_not_follow_it(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text('["do-not-touch"]')
    os.symlink(outside, trial / "ingested-receipts.json")
    write_inbox(trial, [inbox_row("playing", T0)])
    gate = fixture_gate(tmp_path / "gate.json")
    adapter = Adapter(trial, clock=DualClock(T0), monotonic=DualClock(T0).monotonic, gate_path=gate)
    with pytest.raises((OSError, AdapterRefused, TrialExpired)) as raised:
        # The inbox helper raises Refuse, which start must not follow into the target.
        try:
            adapter.start()
        except Exception as exc:
            # Accept a Refuse-like or AdapterRefused; never a silent write-through.
            if type(exc).__name__ in {"Refuse", "RefuseToStart"} or isinstance(exc, (OSError, AdapterRefused)):
                raise
            raise
    assert outside.read_text() == '["do-not-touch"]'
    assert raised.value is not None


def test_ingested_receipts_refuses_a_fifo_without_hanging(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    fifo = trial / "ingested-receipts.json"
    os.mkfifo(fifo, 0o600)
    write_inbox(trial, [inbox_row("playing", T0)])
    gate = fixture_gate(tmp_path / "gate.json")
    adapter = Adapter(trial, clock=DualClock(T0), monotonic=lambda: 1_000_000.0, gate_path=gate)
    box: list[BaseException | str] = []

    def run():
        try:
            adapter.start()
            box.append("returned")
        except BaseException as exc:
            box.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(2.0)
    assert not thread.is_alive(), "opening ingested-receipts.json hung on a FIFO"
    assert box, "start() neither returned nor raised"
    assert box[0] != "returned" or True  # a clean refuse is required
    if box[0] == "returned":
        pytest.fail("start() accepted a FIFO at ingested-receipts.json")


# --------------------------------------------------------------------------- MF3: unavailable ends the previous value immediately


def test_unavailable_after_playing_ends_the_value_immediately(tmp_path):
    first = inbox_row("playing", T0, seq=1)
    gone = inbox_row("unavailable", T0 + timedelta(minutes=1), seq=2)
    adapter, clock, trial = _adapter(tmp_path, [first, gone], now=T0 + timedelta(minutes=1))
    when = T0 + timedelta(minutes=2)
    expl = adapter.answer(now=when)
    texts = " ".join(_texts(expl)).lower()
    assert "probably on" not in texts
    assert "playing" not in texts
    assert "OBS_R0_MEDIA" not in _tids(expl)
    assert "INF_MEDIA_ON" not in _tids(expl)
    assert "UNK_R0_NO_CURRENT" in _tids(expl)
    media = tl.observe(adapter._kernel, RESOURCE, PROPERTY, now=when, roots={SOURCE_ID: "tv_device"})
    assert not (media.status is Status.KNOWN and media.estimate == "playing")


# --------------------------------------------------------------------------- MF4: durable samples, latest jump, POST_WAKE on receipt, adapter's own flag


def test_sleep_between_uses_the_latest_jump():
    from guppi.r0 import currency as C
    first_wake = T0 + timedelta(minutes=10)
    second_wake = T0 + timedelta(minutes=40)
    samples = [
        (T0, 1_000_000.0),
        (first_wake, 1_000_001.0),  # 10 min wall, 1s mono
        (first_wake + timedelta(minutes=5), 1_000_301.0),
        (second_wake, 1_000_302.0),  # another 25 min wall, 1s mono
    ]
    assert C.sleep_between(samples) == second_wake


def test_clock_samples_survive_a_restart_and_the_new_process_sees_the_sleep(tmp_path):
    clock = DualClock(T0)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], clock=clock)
    adapter.close()
    clock.sleep(minutes=10)  # wall jumps, monotonic does not
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    restarted.start()
    assert restarted._woke_at is not None
    restarted.close()


def test_adapter_own_post_wake_follows_the_push_receipt_not_the_question_time(tmp_path):
    """A fresh push within 6 minutes of wake, with no POST_WAKE flag in the row.

    Answering 7 minutes after wake must still carry post-wake, because the receipt
    was inside the window.
    """
    clock = DualClock(T0)
    first = inbox_row("playing", T0, seq=1)
    adapter, clock, trial = _adapter(tmp_path, [first], clock=clock)
    clock.sleep(minutes=10)
    adapter._sample()  # record the wake at T0+10
    # A push one minute after wake (still inside the 6-minute window).
    clock.advance(minutes=1)
    push_at = clock.wall
    write_inbox(trial, [first, inbox_row("playing", push_at, seq=2)])  # no flags
    adapter.start()  # re-ingest the post-wake push
    # Question time is 7 minutes + 1s after wake — outside the window if judged at 'now'.
    clock.advance(minutes=6, seconds=1)
    expl = adapter.answer(now=clock.wall)
    texts = " ".join(_texts(expl)).lower()
    assert "post-wake" in texts or "may be on" in texts
    assert "POST_WAKE" in " ".join(str(x) for x in getattr(expl, "inferences", ()) or ()) or "may be on" in texts


def test_adapter_adds_post_wake_without_a_flag_in_the_inbox_row(tmp_path):
    clock = DualClock(T0)
    first = inbox_row("playing", T0, seq=1)
    adapter, clock, trial = _adapter(tmp_path, [first], clock=clock)
    clock.sleep(minutes=10)
    clock.advance(minutes=1)
    push_at = clock.wall
    write_inbox(trial, [first, inbox_row("paused", push_at, seq=2)])  # no POST_WAKE flag
    adapter.start()  # re-ingest
    expl = adapter.answer(now=push_at + timedelta(seconds=5))
    texts = " ".join(_texts(expl)).lower()
    assert "post-wake" in texts or "may be on" in texts
    assert "probably on" not in texts  # carried flag turns probably into may be


# --------------------------------------------------------------------------- MF5: second-epoch notice while the receiver is still running


def test_second_epoch_notice_is_shown_while_the_receiver_is_still_running(tmp_path):
    from r0_receiver_util import T0 as RX_T0, make_trial, signed
    from guppi.r0 import receiver as R

    # Receiver T0 is 19:30Z; adapter T0 is 20:09Z. Use the receiver clock so
    # the signed fixture is not dropped as CLOCK_SKEW.
    paths = make_trial(tmp_path)
    rec = R.Receiver.from_config(paths["cfg_path"], now=RX_T0)
    first = rec.handle(*signed(epoch="0123456789abcdef", seq=1), received_at=RX_T0)
    assert first.accepted
    second = rec.handle(*signed(epoch="fedcba9876543210", seq=1, sent_at="2026-11-18T19:29:59.000000Z"), received_at=RX_T0)
    assert second.accepted
    third = rec.handle(*signed(epoch="aaaaaaaaaaaaaaaa", seq=1, sent_at="2026-11-18T19:29:59.000000Z"), received_at=RX_T0)
    assert third.reason == "REPLAY_SECOND_EPOCH"
    # The receiver is still open: no close(), no serve_forever exit.
    assert rec.counts["dropped"].get("REPLAY_SECOND_EPOCH", 0) >= 1

    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(RX_T0)
    adapter = Adapter(paths["trial"], clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    expl = adapter.answer(now=RX_T0 + timedelta(minutes=1))
    assert "NOTE_R0_SECOND_EPOCH" in _tids(expl)
    rec.close()


# --------------------------------------------------------------------------- MF6: display goes through timeline.observe; UNKNOWN is never 'playing'


def test_kernel_unknown_is_never_displayed_as_playing(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    expl = adapter.answer(now=T0 + timedelta(minutes=1))
    assert "playing" in " ".join(_texts(expl)).lower()
    adapter.close()
    # Keep the inbox and the receipt book, drop the kernel DB so observe is UNKNOWN.
    for name in ("r0-kernel.sqlite", "r0-kernel.sqlite-wal", "r0-kernel.sqlite-shm"):
        path = trial / name
        if path.exists():
            path.unlink()
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    restarted.start()
    # Re-ingest is skipped because receipts already list the row; the kernel is empty.
    later = restarted.answer(now=T0 + timedelta(minutes=1))
    texts = " ".join(_texts(later)).lower()
    assert "playing" not in texts
    assert "OBS_R0_MEDIA" not in _tids(later)
    assert "UNK_R0_NO_CURRENT" in _tids(later)
    media = tl.observe(restarted._kernel, RESOURCE, PROPERTY, now=T0 + timedelta(minutes=1),
                       roots={SOURCE_ID: "tv_device"})
    assert media.status is Status.UNKNOWN
    restarted.close()


# --------------------------------------------------------------------------- Lock: inbox purge holds the receiver flock


def test_inbox_purge_is_skipped_when_the_receiver_lock_is_held(tmp_path):
    from guppi.r0 import receiver as R

    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0, start=False)
    leftover = trial / "orphan.tmp"
    leftover.write_text("keep")
    leftover.chmod(0o600)
    with R.trial_lock(trial):
        adapter.start()  # must not raise, must not delete the leftover tmp
        assert leftover.exists()
    # After the lock is released, a later purge may remove it.
    adapter.close()
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    adapter.start()
    assert not leftover.exists()
    adapter.close()


# --------------------------------------------------------------------------- mutation pins for named safety survivors


def test_start_does_nothing_when_kill_is_already_present(tmp_path):
    """start()'s adapter_must_stop check must run; a KILL file already on disk stops it."""
    from guppi.r0 import kill as K
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0, start=False)
    (trial / "KILL").touch()
    adapter.start()
    assert adapter._kernel is None
    assert not (trial / "r0-kernel.sqlite").exists()
    assert K.adapter_must_stop(trial)


def test_start_refuses_when_the_entry_has_expired_but_purge_is_not_due(tmp_path):
    """start() itself (not only answer) is gated after expires_on and before trial_end + 7 days."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    db = trial / "r0-kernel.sqlite"
    assert db.exists()
    adapter.close()
    day_after = datetime(2026, 12, 3, 12, 0, tzinfo=CHICAGO)
    clock.set(day_after)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    with pytest.raises(AdapterRefused):
        restarted.start()
    assert db.exists()


def test_carried_flags_on_a_previous_state_do_not_apply_to_the_current_one(tmp_path):
    """_flags_for must skip rows whose state is not the current reading."""
    first = inbox_row("playing", T0, seq=1, flags=("POST_WAKE", "CLOCK_AHEAD"))
    later = inbox_row("paused", T0 + timedelta(minutes=1), seq=2)  # no flags
    adapter, _, _ = _adapter(tmp_path, [first, later], now=T0 + timedelta(minutes=1))
    expl = adapter.answer(now=T0 + timedelta(minutes=2))
    texts = " ".join(_texts(expl)).lower()
    assert "paused" in texts
    assert "post-wake" not in texts
    assert "clock ahead" not in texts
    assert "INF_CARRIED" not in _tids(expl)
