"""Red tests for the lead's should-fixes after Bedrock's re-check 5 of #35 (head 058c07d).

(a) D3 residual: deleting or rewriting BOTH trial-end records and then adding a
later gate entry must not extend retention.  Fail closed: the adapter either
refuses or keeps the earliest end still on record.  The end only moves earlier.
(b) ~/guppi-r0 itself a symlink, or a trial whose parent resolves through a
symlink (outside ~/guppi-r0), is refused at start.

Offline, fixture-exception only.  Never writes the live gate.  A passing test
is not authorization.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from guppi.r0.adapter import Adapter, AdapterRefused, TrialExpired
from r0_adapter_util import DualClock, T0, _entry, fixture_gate, inbox_row, write_inbox

CHICAGO = ZoneInfo("America/Chicago")
LATER = "2026-12-30"


def _ct(y, m, d, h=0, mi=0, s=0):
    return datetime(y, m, d, h, mi, s, tzinfo=CHICAGO)


def _real_trial(where: Path, rows) -> Path:
    where.mkdir(parents=True, exist_ok=True)
    write_inbox(where, rows)
    return where


def _texts(result):
    if isinstance(result, str):
        return result
    return " ".join(line.text for line in result.lines)


def _records(trial: Path):
    return trial / "trial-end.json", trial.parent / (trial.name + ".trial-end.json")


def _first_run(tmp_path, when):
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", (when - timedelta(minutes=1)).astimezone(timezone.utc))])
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(when)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    assert "playing" in _texts(adapter.answer(now=when)).lower()
    adapter.close()
    return trial, gate


def _restart_must_not_extend(trial, gate, when):
    """After the original erase date (2026-12-02 + 7 days) the restart refuses or erases; it never answers."""
    clock = DualClock(when)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    with pytest.raises((TrialExpired, AdapterRefused)):
        restarted.start()
    with pytest.raises((TrialExpired, AdapterRefused)):
        restarted.answer(now=when)


# --------------------------------------------------------------------------- (a) both trial-end records


def test_deleting_both_trial_end_records_then_a_later_gate_entry_does_not_extend_retention(tmp_path):
    trial, gate = _first_run(tmp_path, _ct(2026, 12, 2, 12))
    for path in _records(trial):
        path.unlink()
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    _restart_must_not_extend(trial, gate, _ct(2026, 12, 10, 12))


def test_rewriting_both_trial_end_records_later_then_a_later_gate_entry_does_not_extend_retention(tmp_path):
    trial, gate = _first_run(tmp_path, _ct(2026, 12, 2, 12))
    for path in _records(trial):
        path.write_text('{"trial_end":"%s"}\n' % LATER)
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    _restart_must_not_extend(trial, gate, _ct(2026, 12, 10, 12))


def test_corrupting_both_trial_end_records_then_a_later_gate_entry_does_not_extend_retention(tmp_path):
    trial, gate = _first_run(tmp_path, _ct(2026, 12, 2, 12))
    for path in _records(trial):
        path.write_text("{not json")
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    _restart_must_not_extend(trial, gate, _ct(2026, 12, 10, 12))


def test_both_records_deleted_before_the_end_then_a_later_entry_still_ends_on_the_original_date(tmp_path):
    """Deleted mid-trial (before the end), restarted with a later entry, then asked after the original erase date."""
    trial, gate = _first_run(tmp_path, _ct(2026, 11, 25, 12))
    for path in _records(trial):
        path.unlink()
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    clock = DualClock(_ct(2026, 11, 26, 12))
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    try:
        restarted.start()
    except (AdapterRefused, TrialExpired):
        return
    after = _ct(2026, 12, 10, 12)
    clock.advance(seconds=int((after - _ct(2026, 11, 26, 12)).total_seconds()))
    with pytest.raises((TrialExpired, AdapterRefused)):
        restarted.answer(now=after)


def test_records_rewritten_later_while_running_do_not_extend_retention_for_that_instance(tmp_path):
    start = _ct(2026, 12, 2, 12)
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", (start - timedelta(minutes=1)).astimezone(timezone.utc))])
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(start)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    for path in _records(trial):
        path.write_text('{"trial_end":"%s"}\n' % LATER)
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    after = _ct(2026, 12, 10, 12)
    clock.advance(seconds=int((after - start).total_seconds()))
    with pytest.raises((TrialExpired, AdapterRefused)):
        adapter.answer(now=after)


def test_a_fresh_trial_with_no_records_and_no_data_still_starts(tmp_path):
    """Control: first start on a new trial records the end and answers."""
    start = _ct(2026, 11, 20, 12)
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", (start - timedelta(minutes=1)).astimezone(timezone.utc))])
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(start)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    assert "playing" in _texts(adapter.answer(now=start)).lower()
    adapter.close()
    assert all(p.exists() for p in _records(trial))


def test_a_legitimately_earlier_gate_entry_still_moves_the_end_earlier(tmp_path):
    """Control: the end can still move earlier after both records are gone."""
    trial, gate = _first_run(tmp_path, _ct(2026, 11, 25, 12))
    fixture_gate(gate, entry=_entry(trial_end="2026-11-28", expires_on="2026-11-28"))
    clock = DualClock(_ct(2026, 12, 6, 12))
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    with pytest.raises(TrialExpired):
        restarted.start()
    assert not (trial / "r0-kernel.sqlite").exists()


# --------------------------------------------------------------------------- (b) symlinked root or parent


def test_trial_root_itself_a_symlink_is_refused_at_start(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    real = _real_trial(elsewhere / "trial-2026-11-18", [inbox_row("playing", T0)])
    root = Path.home() / "guppi-r0"
    root.symlink_to(elsewhere, target_is_directory=True)
    clock = DualClock(T0)
    adapter = Adapter(root / "trial-2026-11-18", clock=clock, monotonic=clock.monotonic,
                      gate_path=fixture_gate(tmp_path / "gate.json"))
    with pytest.raises(AdapterRefused):
        adapter.start()
    assert not (real / "r0-kernel.sqlite").exists()


def test_trial_root_a_symlink_refuses_even_for_a_trial_elsewhere(tmp_path):
    """Erase lines go to ~/guppi-r0/erasures.log; a symlinked root would send them elsewhere."""
    (tmp_path / "rootreal").mkdir()
    (Path.home() / "guppi-r0").symlink_to(tmp_path / "rootreal", target_is_directory=True)
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"))
    with pytest.raises(AdapterRefused):
        adapter.start()
    assert not (trial / "r0-kernel.sqlite").exists()


def test_a_symlinked_parent_outside_the_trial_root_is_refused_at_start(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    real = _real_trial(elsewhere / "trial-2026-11-18", [inbox_row("playing", T0)])
    (tmp_path / "linkparent").symlink_to(elsewhere, target_is_directory=True)
    clock = DualClock(T0)
    adapter = Adapter(tmp_path / "linkparent" / "trial-2026-11-18", clock=clock, monotonic=clock.monotonic,
                      gate_path=fixture_gate(tmp_path / "gate.json"))
    with pytest.raises(AdapterRefused):
        adapter.start()
    assert not (real / "r0-kernel.sqlite").exists()


def test_a_symlinked_grandparent_outside_the_trial_root_is_refused_at_start(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    real = _real_trial(elsewhere / "deep" / "trial-2026-11-18", [inbox_row("playing", T0)])
    (tmp_path / "linkgp").symlink_to(elsewhere, target_is_directory=True)
    clock = DualClock(T0)
    adapter = Adapter(tmp_path / "linkgp" / "deep" / "trial-2026-11-18", clock=clock, monotonic=clock.monotonic,
                      gate_path=fixture_gate(tmp_path / "gate.json"))
    with pytest.raises(AdapterRefused):
        adapter.start()
    assert not (real / "r0-kernel.sqlite").exists()


def test_a_symlinked_parent_swapped_in_after_start_stops_the_next_answer(tmp_path):
    base = tmp_path / "base"
    trial = _real_trial(base / "trial-2026-11-18", [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"))
    adapter.start()
    base.rename(tmp_path / "moved")
    base.symlink_to(tmp_path / "moved", target_is_directory=True)
    try:
        result = adapter.answer(now=T0 + timedelta(seconds=10))
    except (AdapterRefused, TrialExpired):
        return
    assert "playing" not in _texts(result).lower(), result


# --------------------------------------------------------------------------- pins for the fix (ledger, memory, refusal)


def _ledger():
    return Path.home() / "guppi-r0" / "trial-ends.log"


def test_first_start_appends_the_end_to_the_ledger_once(tmp_path):
    trial, gate = _first_run(tmp_path, _ct(2026, 11, 25, 12))
    clock = DualClock(_ct(2026, 11, 26, 12))
    again = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    again.start()
    again.close()
    lines = _ledger().read_text().splitlines()
    assert len(lines) == 1, lines
    assert '"trial_end":"2026-12-02"' in lines[0]
    assert str(trial.resolve()) in lines[0]
    assert (_ledger().stat().st_mode & 0o777) == 0o600


def test_ledger_lines_for_another_trial_are_ignored(tmp_path):
    _ledger().parent.mkdir(parents=True, exist_ok=True)
    _ledger().write_text('{"trial":"/elsewhere/trial","trial_end":"2026-11-01"}\nnot json\n')
    _ledger().chmod(0o600)
    start = _ct(2026, 11, 25, 12)
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", (start - timedelta(minutes=1)).astimezone(timezone.utc))])
    clock = DualClock(start)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"))
    adapter.start()
    assert "playing" in _texts(adapter.answer(now=start)).lower()
    adapter.close()


def test_an_earlier_ledger_line_for_this_trial_wins_over_both_files(tmp_path):
    trial, gate = _first_run(tmp_path, _ct(2026, 11, 25, 12))
    with _ledger().open("a") as fh:
        fh.write('{"trial":"%s","trial_end":"2026-11-27"}\n' % trial.resolve())
    clock = DualClock(_ct(2026, 12, 5, 12))
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    with pytest.raises(TrialExpired):
        restarted.start()
    assert '"trial_end":"2026-11-27"' in (trial / "trial-end.json").read_text()


def test_every_record_gone_with_trial_data_present_refuses_and_never_adopts_the_gate_date(tmp_path):
    trial, gate = _first_run(tmp_path, _ct(2026, 11, 25, 12))
    for path in _records(trial):
        path.unlink()
    _ledger().unlink()
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    clock = DualClock(_ct(2026, 11, 26, 12))
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    with pytest.raises(AdapterRefused, match="no trial end is on record"):
        restarted.start()
    assert not (trial / "trial-end.json").exists(), "the later gate date was recorded"
    assert not _ledger().exists() or LATER not in _ledger().read_text()
    with pytest.raises(AdapterRefused):
        restarted.answer(now=_ct(2026, 11, 26, 12))


def test_every_record_gone_mid_run_the_instance_keeps_the_earliest_end_it_saw(tmp_path):
    start = _ct(2026, 12, 2, 12)
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", (start - timedelta(minutes=1)).astimezone(timezone.utc))])
    gate = fixture_gate(tmp_path / "gate.json")
    clock = DualClock(start)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    for path in _records(trial):
        path.write_text('{"trial_end":"%s"}\n' % LATER)
    _ledger().write_text('{"trial":"%s","trial_end":"%s"}\n' % (trial.resolve(), LATER))
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    after = _ct(2026, 12, 10, 12)
    clock.advance(seconds=int((after - start).total_seconds()))
    with pytest.raises(TrialExpired):
        adapter.answer(now=after)
    assert not (trial / "r0-kernel.sqlite").exists()


def test_a_symlinked_ledger_is_never_followed(tmp_path):
    outside = tmp_path / "outside.log"
    outside.write_text("")
    _ledger().parent.mkdir(parents=True, exist_ok=True)
    _ledger().symlink_to(outside)
    start = _ct(2026, 11, 25, 12)
    trial = _real_trial(tmp_path / "trial", [inbox_row("playing", (start - timedelta(minutes=1)).astimezone(timezone.utc))])
    clock = DualClock(start)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"))
    adapter.start()
    adapter.close()
    assert outside.read_text() == ""
