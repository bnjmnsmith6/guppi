"""Red tests for Bedrock's PR #33 re-check at e7216c8 / 68966ea.

Blockers: running ingest, trial+7 erase in every gate/KILL/lock case, sleep
across a restart, and scan bypasses.  Also the 'since' meaning (spec 4.1).

Offline, fixture-exception only.  Never writes the live gate.  A passing test
is not authorization.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from guppi.r0 import defaults as D
from guppi.r0 import receiver as R
from guppi.r0.adapter import Adapter, ERASED_ANSWER, TrialExpired
from r0_adapter_util import (
    DualClock, T0, _entry, fixture_gate, inbox_row, write_inbox,
)

CHICAGO = ZoneInfo("America/Chicago")
ERASE_AT = datetime(2026, 12, 9, 0, 0, 1, tzinfo=CHICAGO)


def _texts(expl):
    return [line.text for line in expl.lines]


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


def _assert_erased(trial, raised=None):
    if raised is not None:
        assert ERASED_ANSWER in str(raised.value)
    assert not (trial / "r0-kernel.sqlite").exists()
    assert not (trial / "r0-kernel.sqlite-wal").exists()
    assert not (trial / "r0-kernel.sqlite-shm").exists()
    assert not (trial / "ingested-receipts.json").exists()
    assert not (trial / "clock-samples.json").exists()


# --------------------------------------------------------------------------- blocker 1: a running adapter must ingest new pushes


def test_running_adapter_ingests_unavailable_one_minute_later_and_must_not_say_probably_on(tmp_path):
    """The same instance that said 'probably on' must ingest a later 'unavailable' push."""
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    first = adapter.answer(now=T0 + timedelta(seconds=10))
    texts = " ".join(_texts(first)).lower()
    assert "probably on" in texts
    # Advance wall and monotonic together so this is not a host-sleep jump.
    clock.advance(minutes=1)
    later = clock.wall
    write_inbox(trial, [
        inbox_row("playing", T0, seq=1),
        inbox_row("unavailable", later, seq=2),
    ])
    second = adapter.answer()
    texts = " ".join(_texts(second)).lower()
    assert "probably on" not in texts
    assert "playing" not in texts


# --------------------------------------------------------------------------- blocker 2: trial+7 erase always runs


def _run_then_jump_to_erase(tmp_path):
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], now=T0)
    assert (trial / "r0-kernel.sqlite").exists()
    assert (trial / "ingested-receipts.json").exists()
    return adapter, clock, trial


def test_erase_runs_with_the_expired_entry_still_present(tmp_path):
    adapter, clock, trial = _run_then_jump_to_erase(tmp_path)
    clock.set(ERASE_AT)
    with pytest.raises(TrialExpired) as raised:
        adapter.answer()
    _assert_erased(trial, raised)


def test_erase_runs_when_the_expired_entry_is_removed(tmp_path):
    adapter, clock, trial = _run_then_jump_to_erase(tmp_path)
    fixture_gate(adapter.gate_path, entry=False)
    clock.set(ERASE_AT)
    with pytest.raises(TrialExpired) as raised:
        adapter.answer()
    _assert_erased(trial, raised)


def test_erase_runs_when_the_gate_is_closed(tmp_path):
    adapter, clock, trial = _run_then_jump_to_erase(tmp_path)
    fixture_gate(adapter.gate_path, entry=_entry(), status="closed")
    clock.set(ERASE_AT)
    with pytest.raises(TrialExpired) as raised:
        adapter.answer()
    _assert_erased(trial, raised)


def test_erase_runs_when_the_gate_file_is_missing(tmp_path):
    adapter, clock, trial = _run_then_jump_to_erase(tmp_path)
    adapter.gate_path.unlink()
    clock.set(ERASE_AT)
    with pytest.raises(TrialExpired) as raised:
        adapter.answer()
    _assert_erased(trial, raised)


def test_erase_runs_when_a_kill_file_is_present(tmp_path):
    adapter, clock, trial = _run_then_jump_to_erase(tmp_path)
    (trial / "KILL").touch()
    clock.set(ERASE_AT)
    with pytest.raises(TrialExpired) as raised:
        adapter.answer()
    _assert_erased(trial, raised)


def test_erase_unlinks_adapter_files_while_the_receiver_holds_the_lock_and_finishes_the_inbox_later(tmp_path):
    adapter, clock, trial = _run_then_jump_to_erase(tmp_path)
    clock.set(ERASE_AT)
    with R.trial_lock(trial):
        with pytest.raises(TrialExpired) as raised:
            adapter.answer()
        assert ERASED_ANSWER in str(raised.value)
        assert not (trial / "ingested-receipts.json").exists()
        assert not (trial / "r0-kernel.sqlite").exists()
        assert not (trial / "clock-samples.json").exists()
        # Inbox may still be present while the lock is held.
    # A later call after the lock is released must finish the inbox purge.
    later = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    with pytest.raises(TrialExpired):
        later.answer()
    assert not (trial / "inbox.jsonl").exists()
    later.close()
    adapter.close()


def test_ingested_receipts_are_pruned_to_48_hours(tmp_path):
    first = inbox_row("playing", T0, seq=1)
    adapter, clock, trial = _adapter(tmp_path, [first], now=T0)
    receipts = json.loads((trial / "ingested-receipts.json").read_text())
    assert first["received_at"] in receipts
    later = T0 + D.INBOX_RETENTION + timedelta(hours=1)
    clock.set(later)
    write_inbox(trial, [first, inbox_row("paused", later, seq=2)])
    adapter.start()
    receipts = json.loads((trial / "ingested-receipts.json").read_text())
    assert first["received_at"] not in receipts
    assert inbox_row("paused", later, seq=2)["received_at"] in receipts
    adapter.close()


def test_erase_purges_clock_samples(tmp_path):
    adapter, clock, trial = _run_then_jump_to_erase(tmp_path)
    assert (trial / "clock-samples.json").exists()
    clock.set(ERASE_AT)
    with pytest.raises(TrialExpired):
        adapter.answer()
    assert not (trial / "clock-samples.json").exists()


# --------------------------------------------------------------------------- blocker 3: sleep across a restart


def test_answer_path_detects_a_nine_minute_sleep_across_a_restart(tmp_path):
    clock = DualClock(T0)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], clock=clock)
    first = adapter.answer(now=T0 + timedelta(seconds=10))
    assert "probably on" in " ".join(_texts(first)).lower()
    adapter.close()
    clock.sleep(minutes=9)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    expl = restarted.answer()
    texts = " ".join(_texts(expl)).lower()
    assert "UNK_R0_NO_CURRENT" in _tids(expl)
    assert "probably on" not in texts
    assert "last heard 9 min ago" not in texts
    restarted.close()


def test_start_path_does_not_treat_a_thirty_second_gap_as_sleep(tmp_path):
    clock = DualClock(T0)
    adapter, clock, trial = _adapter(tmp_path, [inbox_row("playing", T0)], clock=clock)
    adapter.close()
    clock.advance(seconds=30)
    restarted = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=adapter.gate_path)
    restarted.start()
    expl = restarted.answer()
    texts = " ".join(_texts(expl)).lower()
    assert "UNK_R0_NO_CURRENT" not in _tids(expl)
    assert "probably on" in texts
    restarted.close()


# --------------------------------------------------------------------------- decision (a): 'since' is the time of the change, spec 4.1


def test_since_is_the_change_time_not_the_last_heartbeat(tmp_path):
    change = T0  # 2026-11-18T20:09:00Z
    rows = [inbox_row("playing", change, seq=1)]
    for i in range(1, 7):
        rows.append(inbox_row("playing", change + timedelta(minutes=5 * i), seq=1 + i))
    last = change + timedelta(minutes=30)
    adapter, clock, trial = _adapter(tmp_path, rows, now=last)
    expl = adapter.answer(now=last)
    text = expl.lines[0].text
    assert "since 2026-11-18T20:09:00Z" in text
    assert "since 2026-11-18T20:39:00Z" not in text
    adapter.close()


# --------------------------------------------------------------------------- blocker 4: scan bypasses must fail CI


def _ci_unexpected(repo):
    from test_m1_blockers import registration_hits, exact_r0_registration_ok
    return [h for h in registration_hits(repo) if not exact_r0_registration_ok(h, repo=repo)]


def _plant(repo, rel, text):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_scan_fails_source_mapping_imported_under_an_alias(tmp_path):
    repo = tmp_path / "tree"
    _plant(
        repo, "src/guppi/r0/evil.py",
        "from guppi.kernel import SourceMapping as SM, TargetSpec\n"
        "SOURCE_ID = 'r0.ha_tv_readonly'\n"
        "def go(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
        "    m = SM(SOURCE_ID, 'r0.v1', 'r0.inbox@v1', "
        "{('tv_media', 'power'): TargetSpec(ttl_seconds=720, codes={'on': 'on'})})\n",
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "SourceMapping imported under an alias must fail CI"
    assert any("src/guppi/r0/evil.py:" in h for h in unexpected), unexpected


def test_scan_fails_a_mapping_table_held_in_a_variable(tmp_path):
    repo = tmp_path / "tree"
    _plant(
        repo, "src/guppi/r0/evil.py",
        "from guppi.kernel import SourceMapping, TargetSpec\n"
        "SOURCE_ID = 'r0.ha_tv_readonly'\n"
        "def go(k):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n"
        "    table = {('tv_media', 'power'): TargetSpec(ttl_seconds=720, codes={'on': 'on'})}\n"
        "    m = SourceMapping(SOURCE_ID, 'r0.v1', 'r0.inbox@v1', table)\n",
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "a mapping table held in a variable must fail CI"
    assert any("src/guppi/r0/evil.py:" in h for h in unexpected), unexpected


def test_scan_fails_a_local_source_id_near_miss(tmp_path):
    repo = tmp_path / "tree"
    _plant(
        repo, "src/guppi/r0/evil.py",
        "def go(k):\n"
        "    SOURCE_ID = 'r0.ha_tv_readonlx'\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n",
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "a local SOURCE_ID near-miss must fail CI"
    assert any("src/guppi/r0/evil.py:" in h for h in unexpected), unexpected


def test_scan_fails_a_near_miss_used_as_a_default_argument(tmp_path):
    repo = tmp_path / "tree"
    _plant(
        repo, "src/guppi/r0/evil.py",
        "def go(k, SOURCE_ID='r0.ha_tv_readonlx'):\n"
        "    k.register_source(SOURCE_ID, 'd', actor='a')\n",
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "a SOURCE_ID near-miss as a default argument must fail CI"
    assert any("src/guppi/r0/evil.py:" in h for h in unexpected), unexpected


def test_scan_fails_dict_getattribute_eval_and_exec_shapes(tmp_path):
    repo = tmp_path / "tree"
    _plant(
        repo, "tools/sneak_dict.py",
        "def go(k):\n"
        "    type(k).__dict__['register_' + 'source']('x', 'd', actor='a')\n",
    )
    _plant(
        repo, "src/guppi/r0/sneak_getattr.py",
        "def go(k):\n"
        "    k.__getattribute__('register_' + 'source')('x', 'd', actor='a')\n",
    )
    _plant(
        repo, "tools/sneak_eval.py",
        "def go(k):\n"
        "    eval('k.register_' + 'source')\n",
    )
    _plant(
        repo, "src/guppi/r0/sneak_exec.py",
        "def go(k):\n"
        "    exec('k.register_source(\"x\", \"d\")')\n",
    )
    unexpected = _ci_unexpected(repo)
    rels = {h.split(":")[0] for h in unexpected}
    for rel in (
        "tools/sneak_dict.py",
        "src/guppi/r0/sneak_getattr.py",
        "tools/sneak_eval.py",
        "src/guppi/r0/sneak_exec.py",
    ):
        assert rel in rels, f"{rel} must fail CI; hits were {unexpected}"


def test_scan_fails_a_new_file_under_src_guppi_kernel(tmp_path):
    repo = tmp_path / "tree"
    _plant(
        repo, "src/guppi/kernel/sneak.py",
        "def go(k):\n"
        "    k.register_source('r0.ha_tv_readonly', 'd', actor='a')\n",
    )
    unexpected = _ci_unexpected(repo)
    assert unexpected, "a new file under src/guppi/kernel/ must fail CI"
    assert any("src/guppi/kernel/sneak.py:" in h for h in unexpected), unexpected
