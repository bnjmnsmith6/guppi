"""Red tests for Bedrock re-check 3 non-blocking items on the adapter side.

erase-trial records only what it removed, adapter erase lines go to
~/guppi-r0/erasures.log (spec 316, test HOME), the trial+7 erase fails toward
erasing when no date is readable, the recorded trial end only moves earlier,
and "since" says "at least" when older rows were purged.

Offline, fixture-exception only.  Never writes the live gate.  A passing test
is not authorization.
"""
from __future__ import annotations

import errno
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from guppi.r0 import __main__ as cli
from guppi.r0 import erase as E
from guppi.r0.adapter import Adapter, AdapterRefused, TrialExpired
from guppi.r0.erase import EraseTrialError, erase_trial
from guppi.r0.kill import request_stop
from r0_adapter_util import DualClock, T0, _entry, fixture_gate, inbox_row, write_inbox

CHICAGO = ZoneInfo("America/Chicago")


def _ct(y, m, d, h=0, mi=0, s=0):
    return datetime(y, m, d, h, mi, s, tzinfo=CHICAGO)


def _adapter(tmp_path, rows, *, now=None, clock=None, entry=None, start=True):
    trial = tmp_path / "trial"
    trial.mkdir(parents=True, exist_ok=True)
    write_inbox(trial, rows)
    gate = fixture_gate(tmp_path / "gate.json", entry=entry)
    clock = clock or DualClock(now or T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    if start:
        adapter.start()
    return adapter, clock, trial


def _log_lines(path: Path):
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()] if path.exists() else []


# --------------------------------------------------------------------------- erase-trial records what it removed


def _flaky_unlink(monkeypatch, fail_on):
    real = E.os.unlink
    count = {"n": 0}

    def flaky(path, *a, **k):
        count["n"] += 1
        if count["n"] == fail_on:
            raise OSError(errno.EBUSY, "busy")
        return real(path, *a, **k)

    monkeypatch.setattr(E.os, "unlink", flaky)


def _trial_with_files(tmp_path, n=4):
    trial = tmp_path / "trial"
    trial.mkdir()
    write_inbox(trial, [inbox_row("playing", T0)])
    for i in range(n - 2):
        (trial / f"f{i}.bin").write_bytes(b"x" * 8)
    request_stop(trial)
    return trial


def test_a_failed_delete_records_a_failure_with_the_real_counts_not_a_success(tmp_path, monkeypatch):
    trial = _trial_with_files(tmp_path)
    before = sorted(p.name for p in trial.iterdir())
    _flaky_unlink(monkeypatch, fail_on=2)
    log = tmp_path / "erasures.log"
    with pytest.raises(EraseTrialError):
        erase_trial(trial, now=T0, erasures_log=log)
    left = sorted(p.name for p in trial.iterdir())
    removed = len(before) - len(left)
    lines = _log_lines(log)
    assert lines, "a failed erase must still leave a counts-only line"
    assert all(line["kind"] != "erase" for line in lines), lines
    assert lines[-1]["kind"] == "erase_failed"
    assert lines[-1]["files_removed"] == removed
    assert E.is_erased(trial), "the stop marker must stay after a failed delete"


def test_a_successful_erase_records_after_the_delete_with_the_real_counts(tmp_path):
    trial = _trial_with_files(tmp_path, n=5)
    files = len(list(trial.iterdir())) + 1  # + the folder itself
    log = tmp_path / "erasures.log"
    record = erase_trial(trial, now=T0, erasures_log=log)
    assert not trial.exists()
    line = _log_lines(log)[-1]
    assert line == record
    assert line["kind"] == "erase"
    assert line["files_removed"] == files


def test_the_cli_reports_a_failed_erase_without_a_traceback(tmp_path, monkeypatch, capsys):
    trial = _trial_with_files(tmp_path)
    _flaky_unlink(monkeypatch, fail_on=2)
    log = tmp_path / "erasures.log"
    assert cli.main(["erase-trial", str(trial), "--erasures-log", str(log)]) == 1
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert "erase" in err.lower()


# --------------------------------------------------------------------------- adapter erase lines go to ~/guppi-r0/erasures.log


def test_adapter_erase_lines_go_to_home_guppi_r0_erasures_log(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    assert Path(adapter.erasures_log) == home / "guppi-r0" / "erasures.log"
    clock.set(_ct(2026, 12, 9, 0, 0, 1))
    with pytest.raises(TrialExpired):
        adapter.answer()
    assert not (trial / "erasures.log").exists()
    lines = _log_lines(home / "guppi-r0" / "erasures.log")
    assert lines and lines[-1]["kind"] == "erase"
    assert "playing" not in (home / "guppi-r0" / "erasures.log").read_text()


def test_the_r0_tests_never_use_the_real_home():
    """conftest points HOME at a per-test temporary folder, so ~/guppi-r0/erasures.log is never the real one."""
    assert Path.home().name.startswith("r0home"), Path.home()


# --------------------------------------------------------------------------- erase fails toward erasing with no readable date


@pytest.mark.parametrize("damage", ["corrupt", "missing"])
@pytest.mark.parametrize("when", [_ct(2026, 12, 20, 12), _ct(2026, 12, 1, 12)])
def test_gate_entry_removed_and_trial_end_unreadable_still_erases(tmp_path, damage, when):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    adapter.close()
    fixture_gate(adapter.gate_path, entry=False)
    te = trial / "trial-end.json"
    if damage == "corrupt":
        te.write_text("{not json")
    else:
        te.unlink()
    clock2 = DualClock(when)
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=adapter.gate_path)
    with pytest.raises(TrialExpired):
        restarted.start()
    for name in ("r0-kernel.sqlite", "ingested-receipts.json", "clock-samples.json", "inbox.jsonl"):
        assert not (trial / name).exists(), name


def test_no_gate_entry_and_no_trial_data_is_still_a_plain_refusal(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0, start=False,
                                     entry=None)
    fixture_gate(adapter.gate_path, entry=False)
    with pytest.raises(AdapterRefused):
        adapter.start()
    assert (trial / "inbox.jsonl").exists()


# --------------------------------------------------------------------------- the recorded trial end only moves earlier


def test_a_later_gate_entry_never_extends_retention(tmp_path):
    t1 = _ct(2026, 12, 2, 12)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", t1 - timedelta(minutes=1))], now=t1)
    adapter.answer(now=t1)
    adapter.close()
    fixture_gate(adapter.gate_path, entry=_entry(trial_end="2026-12-30", expires_on="2026-12-30"))
    clock2 = DualClock(_ct(2026, 12, 10, 12))
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=adapter.gate_path)
    with pytest.raises(TrialExpired):
        restarted.start()
    assert not (trial / "r0-kernel.sqlite").exists()
    assert json.loads((trial / "trial-end.json").read_text())["trial_end"] == "2026-12-02"


def test_a_later_gate_entry_does_not_rewrite_the_recorded_trial_end(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.close()
    fixture_gate(adapter.gate_path, entry=_entry(trial_end="2026-12-30", expires_on="2026-12-30"))
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    restarted.start()
    assert json.loads((trial / "trial-end.json").read_text())["trial_end"] == "2026-12-02"
    restarted.close()


def test_an_earlier_gate_entry_moves_the_recorded_trial_end_earlier(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.close()
    fixture_gate(adapter.gate_path, entry=_entry(trial_end="2026-11-25", expires_on="2026-11-25"))
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    restarted.start()
    assert json.loads((trial / "trial-end.json").read_text())["trial_end"] == "2026-11-25"
    restarted.close()
    fixture_gate(adapter.gate_path, entry=_entry())  # back to 2026-12-02: must not move later again
    clock.set(_ct(2026, 12, 2, 0, 0, 1))
    again = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    with pytest.raises(TrialExpired):
        again.start()


# --------------------------------------------------------------------------- "since" older than the 48 h inbox


def test_since_says_at_least_when_the_change_row_was_purged(tmp_path):
    now = T0 + timedelta(minutes=1)
    old = T0 - timedelta(hours=50)
    rows = [inbox_row("playing", old, seq=1)] + [
        inbox_row("playing", T0 - timedelta(hours=h), seq=2 + i) for i, h in enumerate((47, 24, 0))]
    adapter, clock, trial = _adapter(tmp_path, rows, now=now)
    text = adapter.answer(now=now).lines[0].text
    assert "since at least 2026-11-16T21:09:00Z" in text, text
    adapter.close()


def test_since_is_exact_when_nothing_older_was_purged(tmp_path):
    rows = [inbox_row("playing", T0 - timedelta(hours=47), seq=1), inbox_row("playing", T0, seq=2)]
    now = T0 + timedelta(minutes=1)
    adapter, clock, trial = _adapter(tmp_path, rows, now=now)
    text = adapter.answer(now=now).lines[0].text
    assert "since 2026-11-16T21:09:00Z" in text, text
    assert "at least" not in text
    adapter.close()
