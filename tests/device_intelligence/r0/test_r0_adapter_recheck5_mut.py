"""Re-check 5: behavioural tests for mutation survivors in safety checks (identity, halt, folder, close, marker).

Each test pins a documented safety property of the adapter's second-layer checks.
They were written red against the named surviving mutant (see the pack's red
evidence), not to raise a score.  Offline, fixture-exception only.  A passing
test is not authorization.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import timedelta



from guppi.r0.adapter import GONE_ANSWER, Adapter
from guppi.r0.erase import erase_trial
from guppi.r0.kill import request_stop
from r0_adapter_util import DualClock, T0, fixture_gate, inbox_row, write_inbox


def _started(tmp_path):
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=fixture_gate(tmp_path / "gate.json"))
    adapter.start()
    return trial, adapter


def _closed(kernel) -> bool:
    try:
        kernel._conn.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


# survivors _identity:bool and _identity:if-false
def test_identity_is_none_when_the_kernel_db_is_not_a_regular_file(tmp_path):
    trial, adapter = _started(tmp_path)
    adapter.close()
    db = trial / "r0-kernel.sqlite"
    os.replace(db, trial / "real.sqlite")
    db.symlink_to(trial / "real.sqlite")
    assert adapter._identity() is None


def test_identity_is_none_when_the_trial_path_is_not_a_directory(tmp_path):
    trial, adapter = _started(tmp_path)
    adapter.close()
    os.replace(trial, tmp_path / "moved")
    trial.symlink_to(tmp_path / "moved", target_is_directory=True)
    assert adapter._identity() is None


# survivors _halt:del-stmt (kernel.close) and _halt:if-false
def test_an_erase_closes_the_open_kernel_and_drops_it(tmp_path):
    trial, adapter = _started(tmp_path)
    kernel = adapter._kernel
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    assert adapter.answer(now=T0 + timedelta(minutes=2)) == GONE_ANSWER
    assert adapter._kernel is None
    assert _closed(kernel), "the kernel connection stayed open after the erase"


# survivor close:del-stmt
def test_close_closes_the_kernel_connection(tmp_path):
    _trial, adapter = _started(tmp_path)
    kernel = adapter._kernel
    adapter.close()
    assert adapter._kernel is None
    assert _closed(kernel)


# survivors _folder_ok:if-false and _persist_trial_end:if-false
def test_no_write_lands_in_a_folder_recreated_after_an_erase(tmp_path):
    trial, adapter = _started(tmp_path)
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    trial.mkdir()
    assert adapter._folder_ok() is False
    adapter._persist_trial_end({"trial_end": "2026-12-02"})
    adapter._persist_samples()
    assert sorted(p.name for p in trial.iterdir()) == []


# survivor erase <module>:mod-str .ERASED (the documented marker name)
def test_the_stop_marker_is_trial_name_dot_erased_beside_the_folder(tmp_path):
    trial, adapter = _started(tmp_path)
    adapter.close()
    request_stop(trial)
    erase_trial(trial, now=T0 + timedelta(minutes=1), erasures_log=tmp_path / "erasures.log")
    assert (tmp_path / "trial.ERASED").is_file()
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith("trial")) == [
        "trial.ERASED", "trial.trial-end.json"]
