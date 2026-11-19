"""Red tests for Bedrock's re-check 3 of the R0 adapter (#33 at 677082d, #35 at a3004c1).

Blockers: erase-trial must stop a running adapter, no false sleep after a
restart, "since" resets on an outage, and the adapter.py scan fails closed.

Offline, fixture-exception only.  Never writes the live gate.  A passing test
is not authorization.
"""
from __future__ import annotations

import shutil
from datetime import timedelta

import pytest

from guppi.r0 import erase as E
from guppi.r0.adapter import Adapter
from guppi.r0.erase import erase_trial
from guppi.r0.kill import STOPPED_ANSWER, request_stop
from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox


def _texts(expl):
    return [line.text for line in expl.lines]


def _tids(expl):
    return [line.template for line in expl.lines]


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


def _no_reading(result):
    """A stopped/erased result: a plain string that never shows a reading."""
    assert isinstance(result, str), result
    assert "no current reading" in result
    assert "playing" not in result
    assert "HA still reports" not in result


# --------------------------------------------------------------------------- blocker 1: erase-trial stops a running adapter


def test_answer_stop_erase_answer_on_the_same_instance_gives_no_reading_and_no_folder(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    first = adapter.answer(now=T0 + timedelta(seconds=10))
    assert "probably on" in " ".join(_texts(first)).lower()
    request_stop(trial)
    assert adapter.answer() == STOPPED_ANSWER
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    assert not trial.exists()
    clock.advance(seconds=20)
    _no_reading(adapter.answer())
    assert not trial.exists(), "the same instance recreated the erased trial folder"
    clock.advance(minutes=2)
    _no_reading(adapter.answer())
    adapter.start()
    assert not trial.exists()
    adapter.close()


def test_erase_without_an_answer_in_between_still_stops_the_same_instance(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    clock.advance(seconds=20)
    _no_reading(adapter.answer())
    assert not trial.exists()
    adapter.close()


def test_erase_leaves_a_persistent_stop_marker_outside_the_erased_folder(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    adapter.close()
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    marker = E.tombstone_path(trial)
    assert marker.parent == trial.parent
    assert marker.exists()
    assert E.is_erased(trial)
    # The marker holds no TV data.
    text = marker.read_text()
    assert "playing" not in text and "media_player" not in text


def test_a_restarted_adapter_after_erase_refuses_and_never_recreates_the_folder(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    gate = adapter.gate_path
    adapter.close()
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    clock.advance(minutes=1)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    restarted.start()
    assert not trial.exists()
    _no_reading(restarted.answer())
    assert not trial.exists()
    restarted.close()


def test_a_receiver_recreating_the_folder_after_erase_does_not_restart_reading(tmp_path):
    """Even if something recreates the folder with fresh rows, the erase marker keeps the adapter stopped."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    clock.advance(seconds=30)
    write_inbox(trial, [inbox_row("playing", clock.wall - timedelta(seconds=5))])
    _no_reading(adapter.answer())
    assert not (trial / "r0-kernel.sqlite").exists()
    assert not (trial / "clock-samples.json").exists()
    assert not (trial / "ingested-receipts.json").exists()
    adapter.close()


def test_a_folder_deleted_under_a_running_adapter_is_never_read_from_the_open_db(tmp_path):
    """No marker (deleted by hand): the open kernel must not answer from a deleted DB."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    shutil.rmtree(trial)
    clock.advance(seconds=20)
    result = adapter.answer()
    if not isinstance(result, str):
        assert "UNK_R0_NO_CURRENT" in _tids(result)
        assert "probably on" not in " ".join(_texts(result)).lower()
    else:
        _no_reading(result)
    assert not trial.exists(), "the running adapter recreated a deleted trial folder"
    adapter.close()


def test_a_db_swapped_under_a_running_adapter_is_refused(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    adapter.answer(now=T0 + timedelta(seconds=10))
    db = trial / "r0-kernel.sqlite"
    moved = tmp_path / "moved.sqlite"
    db.rename(moved)
    db.write_bytes(b"")
    clock.advance(seconds=20)
    result = adapter.answer()
    if not isinstance(result, str):
        assert "probably on" not in " ".join(_texts(result)).lower()
        assert "HA still reports" not in " ".join(_texts(result))
    else:
        _no_reading(result)
    adapter.close()
