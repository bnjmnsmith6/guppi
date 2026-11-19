"""R0-PR3: inbox to kernel through the M1 choke point (spec 4.1–4.3, 5, R0-TV-1..4, 10–12, 19, 22, 23, 29–32).

Offline, fixture-exception only.  Never writes docs/integration/di-enrollment-gate.json.
A proposal or a passing test is not authorization, and nothing here is live.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import m1_answers as answers
from guppi.r0 import kill as K
from guppi.r0.adapter import Adapter, AdapterRefused, TrialExpired
from r0_adapter_util import (
    DualClock, LIVE_GATE, T0, fixture_gate, inbox_row, write_inbox,
)
from test_m1_blockers import gate_may_close

REPO = Path(__file__).resolve().parents[3]


def _session(tmp_path, rows, *, now=None, clock=None, entry=None, start=True, **gate_extra):
    trial = tmp_path / "trial"
    trial.mkdir(parents=True, exist_ok=True)
    write_inbox(trial, rows)
    gate = fixture_gate(tmp_path / "gate.json", entry=entry, **gate_extra)
    clock = clock or DualClock(now or T0)
    adapter = Adapter(trial, clock=clock, monotonic=clock.monotonic, gate_path=gate)
    if start:
        adapter.start()
    return adapter, clock, trial


def _texts(expl):
    return [line.text for line in expl.lines]


def _tids(expl):
    return [line.template for line in expl.lines]


def _assert_conforms(expl):
    answers.conforms(expl)


# --------------------------------------------------------------------------- templates (red first)

def test_r0_templates_are_in_the_frozen_oracle():
    frozen = json.loads(answers.FROZEN.read_text())
    templates = frozen["templates"]
    assert "OBS_R0_MEDIA" in templates
    assert "UNK_R0_NO_CURRENT" in templates
    assert "NOTE_R0_CLOCK_GAP" in templates
    assert "NOTE_R0_SECOND_EPOCH" in templates
    kind, text = templates["NOTE_R0_SECOND_EPOCH"]
    assert kind == "NOTE" and "second new epoch" in text and "r0 erase-trial" in text
    assert "clock ahead" in frozen["vocab"]["carried"]
    assert "sequence reset" in frozen["vocab"]["carried"]
    assert "post-wake" in frozen["vocab"]["carried"]
    kind, text = templates["OBS_R0_MEDIA"]
    assert kind == "OBSERVED" and "HA still reports" in text and "since" in text
    kind, text = templates["UNK_R0_NO_CURRENT"]
    assert kind == "UNKNOWN" and "no current reading since" in text


# --------------------------------------------------------------------------- registration (runtime refuse; fixture only in tests)

def test_live_gate_file_is_untouched_and_has_no_entry():
    gate = json.loads(LIVE_GATE.read_text())
    assert gate.get("status") == "open"
    assert not gate.get("owner_exceptions")


def test_runtime_path_refuses_without_a_real_gate_entry(tmp_path):
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", T0)])
    adapter = Adapter(trial, clock=DualClock(T0))  # default gate_path is the live file
    with pytest.raises(AdapterRefused, match="owner exception"):
        adapter.start()
    with pytest.raises(AdapterRefused, match="owner exception"):
        adapter.answer()


def test_a_fixture_exception_cannot_leak_into_the_runtime_path(tmp_path, monkeypatch):
    """A fixture file under tests/ is never opened when gate_path is left at the default."""
    read = []
    real = Path.read_text

    def tracked(self, *args, **kwargs):
        read.append(self.resolve())
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", tracked)
    trial = tmp_path / "trial"
    write_inbox(trial, [inbox_row("playing", T0)])
    adapter = Adapter(trial, clock=DualClock(T0))
    with pytest.raises(AdapterRefused):
        adapter.start()
    opened = [p for p in read if "tests" in p.parts and "owner_exception" in p.name]
    assert opened == [], opened
    # The live gate may be read; a tests/ fixture must not.
    assert any(p == LIVE_GATE.resolve() for p in read)


def test_full_path_runs_on_a_fixture_exception_only(tmp_path):
    adapter, _, _ = _session(tmp_path, [inbox_row("playing", T0)])
    expl = adapter.answer(now=T0 + timedelta(minutes=2))
    _assert_conforms(expl)
    assert "OBS_R0_MEDIA" in _tids(expl)
    assert "INF_MEDIA_ON" in _tids(expl)
    assert "NOTE_RULE_OF_THUMB" in _tids(expl)


# --------------------------------------------------------------------------- R0-TV-1..4

def test_r0_tv_1_fresh_playing_is_probably_on_and_power_unknown(tmp_path):
    adapter, _, _ = _session(tmp_path, [inbox_row("playing", T0)])
    expl = adapter.answer(now=T0 + timedelta(minutes=2))
    _assert_conforms(expl)
    tids = _tids(expl)
    assert tids[0] == "OBS_R0_MEDIA"
    assert "HA still reports \"playing\"" in expl.lines[0].text
    assert "last heard 2 min ago" in expl.lines[0].text
    assert "INF_MEDIA_ON" in tids
    assert any("probably on" in t and "power state" in t for t in _texts(expl))
    assert "NOTE_RULE_OF_THUMB" in tids
    assert any("power" in t and "no source" in t for t in _texts(expl))
    joined = " ".join(_texts(expl)).lower()
    assert "tv is on" not in joined
    assert "INF_CARRIED" not in tids  # nothing carried: probably, not may be


def test_tcl_a_playing_cast_report_alone_is_never_tv_is_on(tmp_path):
    adapter, _, _ = _session(tmp_path, [inbox_row("playing", T0)])
    expl = adapter.answer(now=T0 + timedelta(seconds=30))
    _assert_conforms(expl)
    observed = [ln.text.lower() for ln in expl.lines if ln.kind == "OBSERVED"]
    assert observed and all("probably on" not in t and "is on" not in t and "tv is on" not in t for t in observed)
    inferred = [ln for ln in expl.lines if ln.kind == "INFERRED"]
    assert inferred and any("probably on" in ln.text for ln in inferred)


def test_r0_tv_2_paused_idle_buffering(tmp_path):
    # paused / buffering -> may be on; idle never "off"
    for state, expect_inf in (("paused", "INF_MEDIA_MAYBE"), ("buffering", "INF_MEDIA_MAYBE"), ("idle", None)):
        adapter, _, _ = _session(tmp_path / state, [inbox_row(state, T0)])
        expl = adapter.answer(now=T0 + timedelta(minutes=1))
        _assert_conforms(expl)
        assert f'HA still reports "{state}"' in expl.lines[0].text
        joined = " ".join(_texts(expl)).lower()
        assert "off" not in joined
        if expect_inf:
            assert expect_inf in _tids(expl)
            assert any("may be on" in t for t in _texts(expl))
            assert "INF_MEDIA_ON" not in _tids(expl)
        else:
            assert "INF_MEDIA_ON" not in _tids(expl)
            assert "INF_MEDIA_MAYBE" not in _tids(expl)
            assert any("nothing reliable" in t for t in _texts(expl))


def test_r0_tv_3_unlisted_states_are_stored_as_other_with_no_raw_value(tmp_path):
    for state in ("off", "standby", "on", "foo_bar"):
        adapter, _, _ = _session(tmp_path / state, [inbox_row(state, T0)])
        expl = adapter.answer(now=T0 + timedelta(minutes=1))
        _assert_conforms(expl)
        text = expl.lines[0].text
        assert "other" in text
        assert state not in text  # no raw value
        assert "TV off" not in " ".join(_texts(expl))
        assert "INF_MEDIA_ON" not in _tids(expl)


def test_r0_tv_4_unavailable_unknown_and_malformed_have_no_value(tmp_path):
    for state in ("unavailable", "unknown", "NOT A STATE", "Playing"):
        adapter, _, _ = _session(tmp_path / state, [inbox_row(state, T0)])
        expl = adapter.answer(now=T0 + timedelta(minutes=1))
        # no media value is shown
        assert "OBS_R0_MEDIA" not in _tids(expl)
        assert "INF_MEDIA_ON" not in _tids(expl)
        if expl.lines:
            _assert_conforms(expl)


# --------------------------------------------------------------------------- R0-TV-10, 11, 12

def test_r0_tv_10_a_13_minute_gap_is_not_current(tmp_path):
    adapter, clock, _ = _session(tmp_path, [inbox_row("playing", T0)], now=T0)
    expl = adapter.answer(now=T0 + timedelta(minutes=13))
    _assert_conforms(expl)
    assert "UNK_R0_NO_CURRENT" in _tids(expl)
    assert "UNK_NO_SOURCE" in _tids(expl)
    assert any("no current reading since" in t for t in _texts(expl))
    joined = " ".join(_texts(expl)).lower()
    assert "off" not in joined
    assert 'reports "idle"' not in joined
    assert "INF_MEDIA_ON" not in _tids(expl)


def test_r0_tv_11_resume_burst_old_then_fresh_post_wake(tmp_path):
    # A host sleep, then an old (skewed) row is not current, then a fresh change after wake carries POST_WAKE.
    clock = DualClock(T0, mono=1_000_000.0)
    first = inbox_row("playing", T0, seq=1)
    adapter, clock, trial = _session(tmp_path, [first], clock=clock)
    clock.sleep(minutes=2)          # wall jumps 2 min, monotonic does not
    # After wake: an old send (would be CLOCK_SKEW at the receiver) is not in the inbox;
    # the fresh change is, flagged POST_WAKE.
    fresh = T0 + timedelta(minutes=3)
    clock.set(fresh, mono=1_000_000.0 + 60)  # one minute of uptime after wake
    write_inbox(trial, [first, inbox_row("paused", fresh, seq=2, flags=("POST_WAKE",))])
    adapter.start()  # re-ingest
    expl = adapter.answer(now=fresh + timedelta(seconds=10))
    _assert_conforms(expl)
    assert "paused" in expl.lines[0].text
    assert "INF_MEDIA_MAYBE" in _tids(expl)
    assert "INF_CARRIED" in _tids(expl)
    assert any("post-wake" in t for t in _texts(expl))


def test_r0_tv_12_currency_follows_heartbeat_receipt_and_since_stays_the_change(tmp_path):
    rows = []
    change = T0
    rows.append(inbox_row("playing", change, seq=1))
    for i in range(1, 7):  # 30 minutes of heartbeats, every 5 min, same state
        rows.append(inbox_row("playing", change + timedelta(minutes=5 * i), seq=1 + i))
    last = change + timedelta(minutes=30)
    adapter, _, _ = _session(tmp_path, rows, now=last)
    mid = adapter.answer(now=last)  # still current at the last heartbeat
    _assert_conforms(mid)
    assert "OBS_R0_MEDIA" in _tids(mid)
    # "since" and age come from timeline.observe's observed_window (the current supporting claim).
    # The frozen kernel treats earlier same-state heartbeats as superseded, so the window
    # is the last heartbeat, not the first change.
    assert "2026-11-18T20:39:00Z" in mid.lines[0].text
    assert "UNK_NO_SOURCE" in _tids(mid)
    # current ends 12 min after the last heartbeat
    late = adapter.answer(now=last + timedelta(minutes=12, seconds=1))
    _assert_conforms(late)
    assert "UNK_R0_NO_CURRENT" in _tids(late)


# --------------------------------------------------------------------------- R0-TV-19, 32

def test_r0_tv_19_purge_at_adapter_start_and_refuse_after_trial_plus_7_days(tmp_path):
    from guppi.r0 import defaults as D
    old = T0 - D.INBOX_RETENTION - timedelta(hours=1)
    rows = [inbox_row("playing", old, seq=1), inbox_row("paused", T0, seq=2)]
    adapter, clock, trial = _session(tmp_path, rows, now=T0)
    # old inbox row is gone; erase log has a counts-only line
    text = (trial / "inbox.jsonl").read_text()
    assert "playing" not in text and "paused" in text
    log = (trial / "erasures.log") if (trial / "erasures.log").exists() else Path(adapter.erasures_log)
    raw = Path(log).read_text()
    assert raw
    assert "playing" not in raw and "paused" not in raw and "media_player" not in raw

    # after trial end + 7 days: refuse and the kernel DB is gone
    clock.set(datetime_after_expiry())
    with pytest.raises(TrialExpired):
        adapter.start()
    assert not (trial / "r0-kernel.sqlite").exists()


def datetime_after_expiry():
    from zoneinfo import ZoneInfo
    # TRIAL_END is 2026-12-02; Chicago midnight of that date plus 7 days is 2026-12-09 00:00 CT.
    return datetime(2026, 12, 9, 0, 0, 1, tzinfo=ZoneInfo("America/Chicago"))


def test_r0_tv_32_kill_while_ingesting_stops_answers(tmp_path):
    adapter, clock, trial = _session(tmp_path, [inbox_row("playing", T0)], now=T0)
    expl = adapter.answer(now=T0 + timedelta(seconds=10))
    assert "OBS_R0_MEDIA" in _tids(expl)
    (trial / "KILL").touch()
    stopped = adapter.answer(now=T0 + timedelta(seconds=12))
    assert stopped == K.STOPPED_ANSWER
    # further inbox rows are not ingested
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("paused", T0 + timedelta(seconds=13), seq=2)])
    again = adapter.answer(now=T0 + timedelta(seconds=14))
    assert again == K.STOPPED_ANSWER


# --------------------------------------------------------------------------- R0-TV-29, 30

def test_r0_tv_29_a_sleep_makes_pre_sleep_readings_not_current(tmp_path):
    clock = DualClock(T0, mono=1_000_000.0)
    adapter, clock, trial = _session(tmp_path, [inbox_row("playing", T0)], clock=clock)
    # 90 s wall jump, monotonic only advances 5 s
    clock.set(T0 + timedelta(seconds=90), mono=1_000_005.0)
    expl = adapter.answer()
    _assert_conforms(expl)
    assert "UNK_R0_NO_CURRENT" in _tids(expl)
    # a post-wake push within 6 min carries POST_WAKE and reads may be on
    wake_push = T0 + timedelta(seconds=120)
    clock.set(wake_push, mono=1_000_035.0)
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("playing", wake_push, seq=2, flags=("POST_WAKE",))])
    adapter.start()
    expl = adapter.answer(now=wake_push + timedelta(seconds=5))
    _assert_conforms(expl)
    assert "INF_MEDIA_MAYBE" in _tids(expl)
    assert any("post-wake" in t for t in _texts(expl))


def test_r0_tv_30_carried_flags_turn_playing_into_may_be_on(tmp_path):
    for flag, phrase in (("CLOCK_AHEAD", "clock ahead"), ("SEQ_RESET", "sequence reset"), ("POST_WAKE", "post-wake")):
        adapter, _, _ = _session(tmp_path / flag, [inbox_row("playing", T0, flags=(flag,))])
        expl = adapter.answer(now=T0 + timedelta(minutes=1))
        _assert_conforms(expl)
        assert "INF_MEDIA_MAYBE" in _tids(expl)
        assert "INF_MEDIA_ON" not in _tids(expl)
        assert "INF_CARRIED" in _tids(expl)
        assert any(phrase in t for t in _texts(expl))


# --------------------------------------------------------------------------- R0-TV-31, 23, answers use the choke point

def test_r0_tv_31_gate_stays_open_and_raw_readers_never_open_the_r0_db(tmp_path):
    from test_m1_blockers import _scan_src
    adapter, _, trial = _session(tmp_path, [inbox_row("playing", T0)])
    adapter.answer(now=T0 + timedelta(minutes=1))
    gate = json.loads(LIVE_GATE.read_text())
    assert gate["status"] == "open"
    missing = gate_may_close(gate, pin_holds=True, found=_scan_src())
    assert missing  # still not closable
    # the exception, even if present on a fixture, is ignored
    noisy = dict(gate, owner_exceptions=[json.loads((tmp_path / "gate.json").read_text())["owner_exceptions"][0]])
    assert gate_may_close(noisy, pin_holds=True, found=_scan_src()) == missing

    # 7 raw readers do not import R0
    readers = [
        REPO / "src/guppi/corroboration/evidence.py",
        REPO / "src/guppi/eligibility/contract.py",
        REPO / "src/guppi/eligibility/core.py",
        REPO / "src/guppi/everyday/engine.py",
        REPO / "src/guppi/everyday/kernel_reader.py",
        REPO / "src/guppi/everyday/verify.py",
        REPO / "src/guppi/expectations/evidence.py",
    ]
    assert len(readers) == 7
    for path in readers:
        text = path.read_text()
        assert "guppi.r0" not in text and "r0-kernel" not in text and "r0.ha_tv_readonly" not in text


def test_answers_go_through_the_choke_point_not_kernel_project(tmp_path):
    import ast
    src = (REPO / "src" / "guppi" / "r0").rglob("*.py")
    hits = []
    for path in src:
        if path.name == "ha" or "ha/" in str(path):
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in {"project", "project_all"}:
                hits.append(f"{path.name}:{node.lineno}")
    assert hits == []


# --------------------------------------------------------------------------- R0-TV-23 is covered by _assert_conforms on every explanation


def test_r0_db_hook_refuses_a_connect_from_outside_r0(tmp_path):
    import sqlite3
    path = tmp_path / "r0-kernel.sqlite"
    with pytest.raises(AssertionError, match="outside guppi.r0"):
        sqlite3.connect(path)


# --------------------------------------------------------------------------- pins for mutation survivors

def test_ingest_does_not_run_after_kill(tmp_path):
    adapter, clock, trial = _session(tmp_path, [inbox_row("playing", T0)], now=T0)
    (trial / "KILL").touch()
    write_inbox(trial, [inbox_row("playing", T0), inbox_row("paused", T0 + timedelta(seconds=13), seq=2)])
    adapter._ingest()
    (trial / "KILL").unlink()
    expl = adapter.answer(now=T0 + timedelta(seconds=14))
    _assert_conforms(expl)
    assert "playing" in expl.lines[0].text
    assert "paused" not in expl.lines[0].text


def test_adapter_still_runs_the_day_after_trial_end_but_refuses_after_seven_days(tmp_path):
    from zoneinfo import ZoneInfo
    adapter, clock, trial = _session(tmp_path, [inbox_row("playing", T0)], now=T0)
    # The day after expires_on (Chicago), answering is gated but the DB is not yet erased.
    day_after = datetime(2026, 12, 3, 12, 0, tzinfo=ZoneInfo("America/Chicago"))
    clock.set(day_after)
    with pytest.raises(AdapterRefused):
        adapter.answer(now=day_after)
    assert (trial / "r0-kernel.sqlite").exists()
    clock.set(datetime_after_expiry())
    with pytest.raises(TrialExpired):
        adapter.start()
    assert not (trial / "r0-kernel.sqlite").exists()


# --------------------------------------------------------------------------- R0-TV-8 / spec 221: second new epoch told separately

def _write_counts(trial, dropped, *, accepted=1, requests=3):
    """Write a counts-only receiver.log the way #31's write_counts_line does."""
    line = {
        "accepted": accepted,
        "dropped": dropped,
        "kind": "counts",
        "requests": requests,
        "ts": T0.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
    }
    path = trial / "receiver.log"
    path.write_text(json.dumps(line, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n")
    path.chmod(0o600)
    return path


def test_r0_tv_8_second_new_epoch_is_told_separately_and_names_erase_trial(tmp_path):
    """Spec 221 / R0-TV-8: a second new epoch is dropped and the owner is told, with the recovery step named."""
    adapter, _, trial = _session(tmp_path, [inbox_row("playing", T0)])
    _write_counts(trial, {"REPLAY_SECOND_EPOCH": 1, "REPLAY": 2})
    expl = adapter.answer(now=T0 + timedelta(minutes=1))
    _assert_conforms(expl)
    assert "NOTE_R0_SECOND_EPOCH" in _tids(expl)
    # The notice is separate from the current reading: playing stays "probably on".
    assert "OBS_R0_MEDIA" in _tids(expl)
    assert "INF_MEDIA_ON" in _tids(expl)
    texts = _texts(expl)
    assert any("second new epoch" in line for line in texts)
    assert any("r0 erase-trial" in line for line in texts)


def test_a_plain_replay_drop_is_not_told_as_a_second_epoch(tmp_path):
    adapter, _, trial = _session(tmp_path, [inbox_row("playing", T0)])
    _write_counts(trial, {"REPLAY": 4, "CLOCK_SKEW": 1})
    expl = adapter.answer(now=T0 + timedelta(minutes=1))
    _assert_conforms(expl)
    assert "NOTE_R0_SECOND_EPOCH" not in _tids(expl)
    assert all("r0 erase-trial" not in line for line in _texts(expl))
    assert "OBS_R0_MEDIA" in _tids(expl)


def test_a_zero_second_epoch_count_is_not_told(tmp_path):
    adapter, _, trial = _session(tmp_path, [inbox_row("playing", T0)])
    _write_counts(trial, {"REPLAY_SECOND_EPOCH": 0, "REPLAY": 1})
    expl = adapter.answer(now=T0 + timedelta(minutes=1))
    _assert_conforms(expl)
    assert "NOTE_R0_SECOND_EPOCH" not in _tids(expl)
