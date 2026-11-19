"""Re-check 6 tests for #35 (head 92c9595, product 7b1d481).

BL1: after a folder swap (or a mid-run kernel-DB delete) the same instance
stays stopped: the first post-change answer is GONE_ANSWER, and later answers
still show no reading and never surface swapped-in data.
BL2: registering a foreign resource through EvidenceKernel.register_resource
(the class method, around the instance wrapper) makes the next answer and a
restart refuse, with no reading.
Should-fix: pin the module-level stop and refusal strings; isolate each
trial-end record layer.

Offline, fixture-exception only.  Never writes the live gate.  A passing test
is not authorization.  Product code is unchanged.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from guppi.kernel import EvidenceKernel, PropertySpec, ResourceSpec, ValueType
from guppi.r0 import adapter as adapter_mod
from guppi.r0.adapter import (
    ACTOR,
    ADAPTER_REF,
    DISPLAY,
    ERASED_ANSWER,
    GONE_ANSWER,
    GUARD_REFUSAL,
    IDENTITY_REFUSAL,
    MEDIA_TTL,
    RECEIPTS_WORD,
    SPECS,
    SYMLINK_REFUSAL,
    TRIAL_END_REFUSAL,
    Adapter,
    AdapterRefused,
    TrialExpired,
)
from guppi.r0.exception_check import PROPERTY, RESOURCE
from r0_adapter_util import DualClock, T0, _entry, fixture_gate, inbox_row, write_inbox

CHICAGO = ZoneInfo("America/Chicago")
LATER = "2026-12-30"
FOREIGN_RESOURCE = "other_device"
# Literals (not the module constants) so a mod-str of the constant still fails these tests.
GONE_TEXT = "R0 is stopped; trial data erased; no current reading"
ERASED_TEXT = "R0 trial ended; data erased"
GUARD_TEXT = "the R0 kernel holds a source or mapping outside the owner exception"
GUARD_FOREIGN_TEXT = GUARD_TEXT + ": a resource other than tv_media is registered"
TRIAL_END_TEXT = "trial data exists but no trial end is on record"
SYMLINK_TEXT = "trial directory must not be a symlink"
IDENTITY_TEXT = "trial directory or kernel DB cannot be identified"


def _texts(result):
    if isinstance(result, str):
        return result
    return " ".join(line.text for line in result.lines)


def _is_reading(result) -> bool:
    """Adapter string results are stop/erase messages; an explanation object is a reading."""
    return not isinstance(result, str)


def _gate(tmp_path):
    return fixture_gate(tmp_path / "gate.json")


def _started(tmp_path, state="playing", when=T0):
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row(state, when)])
    clock = DualClock(when)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    adapter.start()
    return trial, adapter, clock


def _ledger():
    return Path.home() / "guppi-r0" / "trial-ends.log"


def _records(trial: Path):
    return trial / "trial-end.json", trial.parent / (trial.name + ".trial-end.json")


def _ct(y, m, d, h=0, mi=0, s=0):
    return datetime(y, m, d, h, mi, s, tzinfo=CHICAGO)


def _no_reading(result):
    assert isinstance(result, str), result
    assert result == GONE_TEXT, result
    assert GONE_ANSWER == GONE_TEXT
    assert "no current reading" in result
    lowered = result.lower()
    assert "playing" not in lowered
    assert "paused" not in lowered
    assert "idle" not in lowered
    assert "ha still reports" not in lowered


# --------------------------------------------------------------------------- BL1: halt latch


def test_a_swapped_in_trial_folder_keeps_the_instance_stopped_with_no_swapped_reading(tmp_path):
    """Answer once, bind-swap a populated folder in, then answer three times.

    The first post-swap answer is GONE_ANSWER.  The next two still show no
    reading, and the swapped-in folder's state never appears.  Kills
    `_halt:del-stmt:199` (the latch) and `_gone:if-false:208`.
    """
    trial, adapter, clock = _started(tmp_path, "playing")
    first = adapter.answer(now=T0 + timedelta(seconds=10))
    assert _is_reading(first), first
    assert "playing" in _texts(first).lower()

    other = tmp_path / "other"
    write_inbox(other, [inbox_row("paused", T0)])
    other_clock = DualClock(T0)
    other_adapter = Adapter(other, clock=other_clock, monotonic=other_clock.monotonic, gate_path=adapter.gate_path)
    other_adapter.start()
    other_first = other_adapter.answer(now=T0 + timedelta(seconds=10))
    assert _is_reading(other_first), other_first
    assert "paused" in _texts(other_first).lower()
    other_adapter.close()

    moved = tmp_path / "trial-moved"
    os.rename(trial, moved)
    os.rename(other, trial)

    clock.advance(seconds=20)
    second = adapter.answer()
    assert second == GONE_TEXT
    _no_reading(second)
    assert "paused" not in _texts(second).lower()

    clock.advance(seconds=20)
    third = adapter.answer()
    _no_reading(third)
    assert "paused" not in _texts(third).lower()

    clock.advance(seconds=20)
    fourth = adapter.answer()
    _no_reading(fourth)
    assert "paused" not in _texts(fourth).lower()
    adapter.close()


def test_deleting_the_kernel_db_mid_run_keeps_the_instance_stopped(tmp_path):
    """Same latch after a mid-run DB delete: later answers stay gone and do not
    rebuild a reading from the leftover inbox (the unlatched mutant did).
    """
    trial, adapter, clock = _started(tmp_path, "playing")
    first = adapter.answer(now=T0 + timedelta(seconds=10))
    assert _is_reading(first), first

    db = trial / "r0-kernel.sqlite"
    assert db.is_file()
    db.unlink()
    for extra in (Path(str(db) + "-wal"), Path(str(db) + "-shm")):
        if extra.exists():
            extra.unlink()

    clock.advance(seconds=20)
    second = adapter.answer()
    assert second == GONE_TEXT
    _no_reading(second)

    clock.advance(seconds=20)
    third = adapter.answer()
    _no_reading(third)

    clock.advance(seconds=20)
    fourth = adapter.answer()
    _no_reading(fourth)
    adapter.close()


# --------------------------------------------------------------------------- BL2: runtime guard, foreign resource via the class method


def _foreign_spec():
    flag = PropertySpec(
        ValueType.ENUM,
        enum_values=("on", "off"),
        max_ttl_seconds=MEDIA_TTL,
        consequential_values=(),
    )
    return ResourceSpec(FOREIGN_RESOURCE, "sensor", "Other", {"flag": flag})


def test_a_foreign_resource_registered_through_the_class_is_refused_on_answer_and_restart(tmp_path):
    """EvidenceKernel.register_resource around the wrapper trips the B4 guard.

    The next answer and a restart both refuse; neither shows a reading.  Kills
    `guard_problem:bool:871:And` and `guard_problem:if-false:871`.
    """
    trial, adapter, clock = _started(tmp_path, "playing")
    first = adapter.answer(now=T0 + timedelta(seconds=10))
    assert _is_reading(first), first

    EvidenceKernel.register_resource(adapter._kernel, _foreign_spec(), actor="test")

    clock.advance(seconds=5)
    with pytest.raises(AdapterRefused, match=re.escape(GUARD_FOREIGN_TEXT)) as raised:
        adapter.answer()
    assert raised.value.args[0] == GUARD_FOREIGN_TEXT
    with pytest.raises(AdapterRefused, match=re.escape(GUARD_FOREIGN_TEXT)):
        adapter.answer()
    adapter.close()

    clock.advance(seconds=20)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    with pytest.raises(AdapterRefused, match=re.escape(GUARD_FOREIGN_TEXT)) as again:
        restarted.start()
    assert again.value.args[0] == GUARD_FOREIGN_TEXT
    with pytest.raises(AdapterRefused, match=re.escape(GUARD_FOREIGN_TEXT)):
        restarted.answer()
    restarted.close()


# --------------------------------------------------------------------------- should-fix: pin the 17 module-level stop/refusal / string survivors


def test_stop_and_refusal_texts_and_module_string_constants_are_exact():
    """Pins the 17 surviving adapter.py module-level string constants (mod-str).

    The six named stop/refusal texts plus ADAPTER_REF, DISPLAY, ACTOR,
    RECEIPTS_WORD, the media SPECS values, and the module docstring opening.
    """
    assert TRIAL_END_REFUSAL == "trial data exists but no trial end is on record"
    assert GUARD_REFUSAL == "the R0 kernel holds a source or mapping outside the owner exception"
    assert SYMLINK_REFUSAL == "trial directory must not be a symlink"
    assert IDENTITY_REFUSAL == "trial directory or kernel DB cannot be identified"
    assert ERASED_ANSWER == "R0 trial ended; data erased"
    assert GONE_ANSWER == "R0 is stopped; trial data erased; no current reading"
    assert ADAPTER_REF == "r0.inbox@v1"
    assert DISPLAY == "TV"
    assert ACTOR == "r0-adapter"
    assert RECEIPTS_WORD == "receipts"
    media = SPECS[(RESOURCE, PROPERTY)]
    assert media["values"] == ("playing", "paused", "idle", "buffering", "other")
    assert media["type"] == "enum"
    doc = adapter_mod.__doc__
    assert doc is not None
    assert doc.startswith("R0-PR3 adapter: inbox -> a separate R0 kernel DB, answers only through the M1 choke point.")


def test_symlink_refusal_uses_the_pinned_text(tmp_path):
    real = tmp_path / "trial-real"
    write_inbox(real, [inbox_row("playing", T0)])
    link = tmp_path / "trial"
    link.symlink_to(real, target_is_directory=True)
    clock = DualClock(T0)
    adapter = Adapter(link, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    with pytest.raises(AdapterRefused, match=re.escape(SYMLINK_TEXT)) as raised:
        adapter.start()
    assert raised.value.args[0] == SYMLINK_TEXT


def test_trial_end_refusal_uses_the_pinned_text(tmp_path):
    start = _ct(2026, 11, 25, 12)
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", (start - timedelta(minutes=1)).astimezone(timezone.utc))])
    gate = _gate(tmp_path)
    clock = DualClock(start)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    adapter.close()
    for path in _records(trial):
        path.unlink()
    if _ledger().exists():
        _ledger().unlink()
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    clock2 = DualClock(_ct(2026, 11, 26, 12))
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=gate)
    with pytest.raises(AdapterRefused, match=re.escape(TRIAL_END_TEXT)) as raised:
        restarted.start()
    assert raised.value.args[0] == TRIAL_END_TEXT


def test_erased_answer_uses_the_pinned_text(tmp_path):
    start = _ct(2026, 12, 2, 12)
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", (start - timedelta(minutes=1)).astimezone(timezone.utc))])
    gate = _gate(tmp_path)
    clock = DualClock(start)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    adapter.close()
    later = _ct(2026, 12, 10, 12)
    clock2 = DualClock(later)
    restarted = Adapter(trial, clock=clock2, monotonic=clock2.monotonic, gate_path=gate)
    with pytest.raises(TrialExpired, match=re.escape(ERASED_TEXT)) as raised:
        restarted.start()
    assert raised.value.args[0] == ERASED_TEXT


def test_identity_refusal_uses_the_pinned_text(tmp_path, monkeypatch):
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", T0)])
    clock = DualClock(T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=_gate(tmp_path))
    monkeypatch.setattr(Adapter, "_identity", lambda self: None)
    with pytest.raises(AdapterRefused, match=re.escape(IDENTITY_TEXT)) as raised:
        adapter.start()
    assert raised.value.args[0] == IDENTITY_TEXT


# --------------------------------------------------------------------------- should-fix: each trial-end record layer, alone


def _first_run(tmp_path, when):
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", (when - timedelta(minutes=1)).astimezone(timezone.utc))])
    gate = _gate(tmp_path)
    clock = DualClock(when)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    assert _is_reading(adapter.answer(now=when))
    adapter.close()
    return trial, gate


def _drop_layers(trial, *, keep):
    """Remove every trial-end layer except `keep` ('inside', 'copy', or 'ledger')."""
    inside, copy = _records(trial)
    ledger = _ledger()
    if keep != "inside" and inside.exists():
        inside.unlink()
    if keep != "copy" and copy.exists():
        copy.unlink()
    if keep != "ledger" and ledger.exists():
        ledger.unlink()
    if keep == "inside":
        assert inside.is_file()
    elif keep == "copy":
        assert copy.is_file()
    else:
        assert ledger.is_file()


def _restart_after_erase_date_expires(trial, gate, when):
    clock = DualClock(when)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    with pytest.raises(TrialExpired, match=re.escape(ERASED_TEXT)):
        restarted.start()
    with pytest.raises(TrialExpired, match=re.escape(ERASED_TEXT)):
        restarted.answer(now=when)


@pytest.mark.parametrize("keep", ["inside", "copy", "ledger"])
def test_each_trial_end_layer_alone_still_ends_on_the_original_date(tmp_path, keep):
    """With only one record layer left, a later gate entry does not extend retention."""
    trial, gate = _first_run(tmp_path, _ct(2026, 12, 2, 12))
    _drop_layers(trial, keep=keep)
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    _restart_after_erase_date_expires(trial, gate, _ct(2026, 12, 10, 12))


def test_only_in_memory_end_still_ends_on_the_original_date_mid_run(tmp_path):
    """A running instance that loses every on-disk record still uses the end it saw."""
    start = _ct(2026, 12, 2, 12)
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", (start - timedelta(minutes=1)).astimezone(timezone.utc))])
    gate = _gate(tmp_path)
    clock = DualClock(start)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    adapter.start()
    assert _is_reading(adapter.answer(now=start))
    for path in _records(trial):
        path.unlink()
    if _ledger().exists():
        _ledger().unlink()
    fixture_gate(gate, entry=_entry(trial_end=LATER, expires_on=LATER))
    after = _ct(2026, 12, 10, 12)
    clock.advance(seconds=int((after - start).total_seconds()))
    with pytest.raises(TrialExpired, match=re.escape(ERASED_TEXT)):
        adapter.answer(now=after)
    assert not (trial / "r0-kernel.sqlite").exists()
