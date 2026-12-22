"""Wave 1: offline simulated-household stress and adversarial suite for Device Intelligence (R0 TV pipeline, DI-2 household
awareness, DI-3 tracking).  Tests only; no source file is changed.

Areas:
  (A) multi-device conflicting state: Cast "playing" is a media session, never proof of TV power; conflicts are flagged and no
      side is picked; devices outside the reviewed layout (e.g. a placeholder front-door lock) and read-only boundaries hold.
  (B) flapping Cast sessions: rapid state flapping, duplicate snapshots, heartbeat bursts, rapid "what changed" queries, and
      refused / backwards receipt stamps.
  (C) stale telemetry and clock skew: freshness thresholds, mixed fresh + stale devices, future-dated and backwards-stamped
      reports, R0 sent_at skew handling.
  (D) restart recovery: persisted inbox across receiver and adapter restarts, replayed bodies, pre-start corrupt lines.
  (E) malformed inputs at verify / receiver / payload / DI-2 / DI-3 boundaries and deterministic seeded household fuzzing.

Known, unmerged bugs are deliberately not exercised so this file is green on main: PR #54 (adapter skips receiver
unavailable/unknown rows with state null), PR #55 (inbox read_rows RecursionError on deeply nested lines), and N4 (adapter
post-start None row).  Synthetic data only: the DI-2 placeholder household, throwaway key bytes, a fixture owner exception under
tmp_path.  No network, no Home Assistant, no real home.
"""
from __future__ import annotations

import io
import json
import os
import random
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import di2_answers as oracle
import di2_world as h
import di3_text as t3
import di3_world as d3
import m1_answers as r0_answers
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.awareness import tracking as tr
from guppi.kernel import Status
from guppi.r0 import payload as P
from guppi.r0 import verify as V
from guppi.r0.adapter import Adapter
from guppi.r0.ha import push
from guppi.r0.receiver import Receiver
sys.path.insert(0, str(Path(__file__).resolve().parent / "r0"))  # R0 test helpers live beside the R0 tests

from r0_adapter_util import DualClock, fixture_gate
from r0_helpers import ENTITY, FakeOpener, THROWAWAY_KEY, make_base
from r0_receiver_util import body, inbox_rows, make_trial, sign, signed

T0 = datetime(2026, 11, 18, 20, 9, 0, tzinfo=timezone.utc)
MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
Q = re.compile(r'"(?:[^"\\]|\\.)*"')

TV_MEDIA, TV_POWER = "media_player.tv_a", "binary_sensor.tv_a_power"
PLUG_LOAD, PLUG_DRAW = "binary_sensor.plug_b_load", "sensor.plug_b_power"
LAMP_C, LAMP_E, SPK, SWITCH_F = "light.lamp_c", "light.lamp_e", "media_player.spk_d", "binary_sensor.switch_f_load"
LOCK = "lock.front_door"          # placeholder entity with no route in the reviewed DI-2 layout
MEDIA_STATES = ("playing", "paused", "idle", "buffering")


def bare(text: str) -> str:
    return Q.sub('""', text)


def fmt(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def st(eid, value, when, **kw):
    return h.st(eid, value, when, **kw)


def snap(states, sid="s", **kw):
    return h.snap(states, sid=sid, **kw)


def build(tmp_path, schedule):
    return h.scene(tmp_path, schedule)


def tids(ans):
    return [x.template for x in ans.lines]


def all_lines(ans):
    return [ans.short, *ans.lines]


def is_on(scene, resource="tv_a", now=None):
    """DI-2 'is it on?' with the frozen template oracle and the core invariant: nothing OBSERVED says the device is on/off."""
    ans = answers.is_on(scene, h.layout(), resource, now=now or h.at(10))
    oracle.is_on_ok(ans)
    for x in all_lines(ans):
        assert not re.search(r"\b(is|are) (on|off)\b", bare(x.text), re.IGNORECASE), x.text
        if x.kind == "OBSERVED":
            assert "probably" not in bare(x.text).lower() and "may be" not in bare(x.text).lower(), x.text
    return ans


def room(scene, name, since, now):
    ans = answers.changes(scene, h.layout(), name, since=since, now=now)
    oracle.changes_ok(ans)
    for x in all_lines(ans):
        assert not re.search(r"\bturned (on|off)\b", bare(x.text)) or "not proof" in x.text, x.text
    return ans


def change_texts(ans):
    return [x.text for x in ans.lines if x.template.startswith("HH_CHG_")]


def verdicts(scene, now):
    src = hh.staleness(scene, now=now).sources
    items = src.items() if isinstance(src, dict) else ((s.source_id, s) for s in src)
    return {k: v.verdict for k, v in items}


def power_never_known_without_power_source(scene, now, resource="tv_a"):
    pb = tr.power_basis(scene, resource, now=now)
    for ln in tr.power_lines(scene, resource, now=now):
        t3.line_ok(ln)
        assert not re.search(r"\b(is|are) (on|off)\b", bare(ln.text), re.IGNORECASE), ln.text
    return pb


# ============================================================================================================
# (A) Multi-device conflicting state
# ============================================================================================================
def test_a1_cast_playing_with_lamp_and_unrouted_front_door_lock_is_only_probably_on(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(LAMP_C, "on", h.at(0)),
                                         st(LOCK, "unlocked", h.at(0))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_PROBABLY"
    assert "INF_MEDIA_ON" in tids(ans)
    pb = power_never_known_without_power_source(s, h.at(10))
    assert pb.verdict == "NOT_CURRENT" and tuple(pb.devices) == ()
    assert hh.point(s, ("tv_a", "power"), h.at(10)).status is not Status.KNOWN
    assert (LOCK, "QUARANTINED:UNLISTED") in s.steps[0].skipped
    assert all(eid != LOCK for eid, *_ in s.steps[0].ingested)
    reg = hh.registry(s, h.layout())
    assert any(e.entity_id == LOCK for e in reg.set_aside)
    assert all(LOCK not in bare(x.text) or x.kind != "OBSERVED" for x in all_lines(ans))
    lamp = is_on(s, "lamp_c")
    assert lamp.short.template == "HH_SHORT_REPORTED" and '"on"' in lamp.short.text


def test_a2_cast_playing_while_tv_power_off_and_plug_on_lists_both_sides_and_picks_none(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(TV_POWER, "off", h.at(0)),
                                         st(PLUG_LOAD, "on", h.at(0))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_CONFLICT"
    sides = sorted(x.text for x in ans.lines if x.template == "HH_SIDE_REPORT")
    assert len(sides) == 2 and any('"off"' in t for t in sides) and any('"on"' in t for t in sides)
    assert {(c.kind, c.subject) for c in ans.conflicts} >= {("SOURCES_DISAGREE", ("tv_a", "power"))}
    assert tr.power_basis(s, "tv_a", now=h.at(10)).verdict == "NOT_CURRENT"


def test_a3_cast_playing_against_plug_reporting_off_is_a_reading_vs_suggestion_conflict(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_LOAD, "off", h.at(0))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_CONFLICT"
    assert ("READING_VS_SUGGESTION", ("tv_a", "power")) in {(c.kind, c.subject) for c in ans.conflicts}
    assert any(x.template == "OBS_REPORTED" and '"off"' in x.text for x in ans.lines)


def test_a4_tv_power_sensor_on_same_device_as_cast_is_reported_with_uncertainty_not_confirmed(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(TV_POWER, "on", h.at(0))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_REPORTED_UNCERTAIN"
    assert "NOTE_UNCERTAIN" in tids(ans)
    assert "INF_MEDIA_ON" not in tids(ans)


def test_a5_cast_playing_plus_separate_plug_on_is_reported_from_the_separate_device(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_LOAD, "on", h.at(0))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_REPORTED"
    pb = tr.power_basis(s, "tv_a", now=h.at(10))
    assert pb.verdict == "ONE_DEVICE" and tuple(pb.devices) == ("dev_plug_b",)


def test_a6_other_rooms_do_not_leak_into_the_living_room_answer_under_tv_conflict(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_LOAD, "off", h.at(0)),
                                         st(LAMP_E, "off", h.at(0)), st(SPK, "playing", h.at(0))]))])
    assert is_on(s).short.template == "HH_SHORT_CONFLICT"
    assert is_on(s, "lamp_e").short.template == "HH_SHORT_REPORTED"
    spk = is_on(s, "spk_d")
    assert spk.short.template == "HH_SHORT_NO_POWER"
    ch = room(s, "bedroom", h.at(0), h.at(10))
    assert all("TV" not in bare(t) and "Speaker" not in bare(t) for t in change_texts(ch))


MATRIX = {  # (media, plug power) -> expected short answer.  Probed on main 2154d80 and checked against DI-2 spec 4.4,
    # M1 and infer.py lines 8-10: "probably on" needs a KNOWN "playing" session with nothing carried; "paused" or
    # "buffering" gives the weaker "may be on"; "idle" says nothing reliable about power.  A plug "off" reading against a
    # "probably on" / "may be on" suggestion is a conflict; a plug reading that agrees with, or is not opposed by, the
    # media session is reported (idle: reported with uncertainty).
    ("playing", "on"): "HH_SHORT_REPORTED", ("playing", "off"): "HH_SHORT_CONFLICT", ("playing", None): "HH_SHORT_PROBABLY",
    ("paused", "on"): "HH_SHORT_REPORTED", ("paused", "off"): "HH_SHORT_CONFLICT", ("paused", None): "HH_SHORT_MAYBE",
    ("idle", "on"): "HH_SHORT_REPORTED_UNCERTAIN", ("idle", "off"): "HH_SHORT_REPORTED_UNCERTAIN",
    ("idle", None): "HH_SHORT_UNKNOWN",
    ("buffering", "on"): "HH_SHORT_REPORTED", ("buffering", "off"): "HH_SHORT_CONFLICT", ("buffering", None): "HH_SHORT_MAYBE",
}


@pytest.mark.parametrize("media,power", sorted(MATRIX, key=str))
def test_a7_every_media_state_with_each_power_report_keeps_observation_and_inference_apart(tmp_path, media, power):
    states = [st(TV_MEDIA, media, h.at(0))] + ([st(PLUG_LOAD, power, h.at(0))] if power else [])
    s = build(tmp_path, [(h.at(5), snap(states))])
    ans = is_on(s)
    assert ans.short.template == MATRIX[(media, power)]
    status = hh.point(s, ("tv_a", "power"), h.at(10)).status
    assert (status is Status.KNOWN) == (power is not None)
    if media != "playing":
        assert "INF_MEDIA_ON" not in tids(ans)
    if power is None:
        assert tr.power_basis(s, "tv_a", now=h.at(10)).verdict == "NOT_CURRENT"


def test_a8_read_only_boundary_a_recorded_command_is_never_an_outcome(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_C, "off", h.at(0))], sid="a")),
                         (h.at(15), d3.snap([st(LAMP_C, "off", h.at(0))], "b", events=[d3.cmd(LAMP_C, h.at(12))]))])
    found = [f for f in tr.followups(s, now=h.at(20)) if f.entity_id == LAMP_C]
    assert len(found) == 1 and found[0].outcome == "UNVERIFIED"
    ans = is_on(s, "lamp_c", now=h.at(20))
    assert '"on"' not in ans.short.text
    ch = room(s, "living room", h.at(0), h.at(20))
    assert "HH_ROOM_COMMAND" in tids(ch)
    assert not any('"on"' in t for t in change_texts(ch))


# ============================================================================================================
# (B) Flapping Cast sessions
# ============================================================================================================
FLAP = ["playing", "paused", "playing", "buffering", "playing", "idle", "playing", "paused", "buffering", "playing"]


def test_b1_rapid_flapping_reports_each_session_change_as_media_never_as_power(tmp_path):
    sched = [(h.at(5 + 3 * k), snap([st(TV_MEDIA, v, h.at(4 + 3 * k))], sid=f"f{k}")) for k, v in enumerate(FLAP)]
    s = build(tmp_path, sched)
    ch = room(s, "living room", h.at(0), h.at(40))
    t = tids(ch)
    changes = [i for i, x in enumerate(t) if x.startswith("HH_CHG_")]
    assert len(changes) == len(FLAP)
    assert all(t[i + 1] == "HH_NOTE_MEDIA" for i in changes)
    ans = is_on(s, now=h.at(40))
    assert ans.short.template == "HH_SHORT_PROBABLY"
    assert tr.power_basis(s, "tv_a", now=h.at(40)).status is not Status.KNOWN


def test_b2_duplicate_snapshots_of_the_same_playing_session_add_no_evidence(tmp_path):
    one = build(tmp_path / "one", [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0))], sid="a"))])
    dup = build(tmp_path / "dup", [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0))], sid="a"))]
                + [(h.at(6 + k), snap([st(TV_MEDIA, "playing", h.at(0))], sid=f"d{k}")) for k in range(6)])
    a, b = is_on(one), is_on(dup, now=h.at(15))
    assert a.short.template == b.short.template == "HH_SHORT_PROBABLY"
    assert tr.power_basis(dup, "tv_a", now=h.at(15)).verdict == "NOT_CURRENT"


def test_b3_rapid_since_queries_are_consistent_and_monotone(tmp_path):
    sched = [(h.at(5 + 3 * k), snap([st(TV_MEDIA, v, h.at(4 + 3 * k)), st(LAMP_C, "on" if k % 2 else "off", h.at(4 + 3 * k))],
                                    sid=f"q{k}")) for k, v in enumerate(FLAP)]
    s = build(tmp_path, sched)
    counts = []
    for since in range(0, 40, 2):
        ch = room(s, "living room", h.at(since), h.at(45))
        again = room(s, "living room", h.at(since), h.at(45))
        assert [x.text for x in ch.lines] == [x.text for x in again.lines]
        counts.append(len(change_texts(ch)))
    assert counts == sorted(counts, reverse=True), counts
    with pytest.raises(ValueError):
        answers.changes(s, h.layout(), "living room", since=h.at(50), now=h.at(45))


def test_b4_backwards_receipt_during_flapping_is_never_listed_as_a_change(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "idle", h.at(4))], sid="a")),
                         (h.at(15), snap([st(TV_MEDIA, "playing", h.at(14))], sid="b")),
                         (h.at(10), snap([st(TV_MEDIA, "paused", h.at(4))], sid="c")),
                         (h.at(20), snap([st(TV_MEDIA, "paused", h.at(19))], sid="d"))])
    assert s.steps[2].refused == "replay:RECEIPT_BACKWARDS"
    ch = room(s, "living room", h.at(0), h.at(25))
    assert change_texts(ch) == [
        '"TV A" media state: first reading "idle" (2026-11-01T20:00:05Z).',
        '"TV A" media state: reported "idle", then "playing" (2026-11-01T20:00:15Z).',
        '"TV A" media state: reported "playing", then "paused" (2026-11-01T20:00:20Z).']
    assert "HH_ROOM_REFUSED" in tids(ch)


def test_b5_refused_malformed_snapshot_between_flaps_is_noted_not_silently_dropped(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(4))], sid="a")),
                         (h.at(10), d3.bad()),
                         (h.at(15), snap([st(TV_MEDIA, "paused", h.at(14))], sid="b"))])
    assert s.steps[1].refused is not None
    ch = room(s, "living room", h.at(0), h.at(20))
    assert "HH_ROOM_REFUSED" in tids(ch)
    assert is_on(s, now=h.at(20)).short.template != "HH_SHORT_PROBABLY"


def test_b9_backwards_refusal_after_a_power_change_is_never_listed_as_a_change(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "off", h.at(0))], sid="a")),
                         (h.at(15), snap([st(LAMP_E, "on", h.at(12))], sid="b")),
                         (h.at(10), snap([st(LAMP_E, "off", h.at(0))], sid="c"))])
    assert s.steps[2].refused == "replay:RECEIPT_BACKWARDS"
    ch = room(s, "bedroom", h.at(0), h.at(20))
    assert change_texts(ch) == ['"Lamp E" power: first reading "off" (2026-11-01T20:00:05Z).',
                                '"Lamp E" power: reported "off", then "on" (2026-11-01T20:00:15Z).']
    assert "HH_ROOM_REFUSED" in tids(ch)


def test_b10_a_snapshot_received_exactly_at_since_is_outside_the_window(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "off", h.at(0))], sid="a")),
                         (h.at(15), snap([st(LAMP_E, "on", h.at(12))], sid="b"))])
    at_edge = room(s, "bedroom", h.at(15), h.at(20))
    assert at_edge.short.template == "HH_ROOM_NONE" and change_texts(at_edge) == []
    just_before = room(s, "bedroom", h.at(14), h.at(20))
    assert change_texts(just_before) == ['"Lamp E" power: reported "off", then "on" (2026-11-01T20:00:15Z).']



@pytest.mark.parametrize("gap", [130, 200, 400])
def test_b11_a_forward_malformed_refusal_after_readings_went_stale_is_never_a_change(tmp_path, gap):
    """Bedrock PR #56 review: a forward (not backwards) malformed refusal keeps its own later receipt time; the refused-step skip in
    answers.changes must keep the "became too old" transition evaluated there out of "what changed"."""
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(4)), st(LAMP_C, "on", h.at(4))], sid="a")),
                         (h.at(5 + gap), d3.bad()),
                         (h.at(10 + gap), snap([st(TV_MEDIA, "playing", h.at(9 + gap)), st(LAMP_C, "on", h.at(9 + gap))],
                                               sid="b"))])
    assert s.steps[1].refused is not None and s.steps[1].received_at > s.steps[0].received_at
    refused_only = refused_only_stamps(s)
    assert refused_only == {_stamp(s.steps[1].received_at)}
    ch = room(s, "living room", h.at(0), h.at(20 + gap))
    assert_no_change_from_refused_step(s, ch, refused_only)
    assert "HH_CHG_STALE" not in tids(ch)
    assert "HH_ROOM_REFUSED" in tids(ch)


# ============================================================================================================
# (C) Stale telemetry and clock skew
# ============================================================================================================
def test_c1_mixed_fresh_and_stale_devices_each_keep_their_own_freshness(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_C, "on", h.at(0)), st(LAMP_E, "on", h.at(0))], sid="a")),
                         (h.at(300), snap([st(LAMP_C, "on", h.at(299)), st(TV_MEDIA, "playing", h.at(299))], sid="b"))])
    v = verdicts(s, h.at(305))
    assert v["sim.light.lamp_c"] == "CURRENT"
    assert v["sim.light.lamp_e"] == "STALE"
    assert is_on(s, "lamp_e", now=h.at(305)).short.template == "HH_SHORT_STALE"
    assert is_on(s, "lamp_c", now=h.at(305)).short.template == "HH_SHORT_REPORTED"
    assert is_on(s, now=h.at(305)).short.template == "HH_SHORT_PROBABLY"


@pytest.mark.parametrize("age,current", [(119, True), (120, False), (121, False), (600, False)])
def test_c2_media_freshness_threshold_boundary(tmp_path, age, current):
    s = build(tmp_path, [(h.at(0), snap([st(TV_MEDIA, "playing", h.at(0))]))])
    ans = is_on(s, now=h.at(age))
    if current:
        assert ans.short.template == "HH_SHORT_PROBABLY"
    else:
        assert ans.short.template != "HH_SHORT_PROBABLY" and "INF_MEDIA_ON" not in tids(ans)


def test_c3_stale_playing_session_is_never_called_off(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0))]))])
    ans = is_on(s, now=h.at(900))
    assert "off" not in " ".join(bare(x.text) for x in all_lines(ans)).lower().split()
    assert tr.power_basis(s, "tv_a", now=h.at(900)).status is not Status.KNOWN


def test_c4_future_dated_power_report_does_not_corroborate_playing(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_LOAD, "on", h.at(2 * 86400))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_PROBABLY"
    assert tr.power_basis(s, "tv_a", now=h.at(10)).verdict == "NOT_CURRENT"


def test_c5_backwards_receipt_stamps_cannot_revive_an_old_playing_session(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(4))], sid="a")),
                         (h.at(400), snap([st(TV_MEDIA, "idle", h.at(399))], sid="b")),
                         (h.at(6), snap([st(TV_MEDIA, "playing", h.at(4))], sid="a"))])
    assert s.steps[2].refused is not None
    ans = is_on(s, now=h.at(405))
    assert ans.short.template != "HH_SHORT_PROBABLY"


def _cfg(entity=ENTITY):
    return V.Config(entity_id=entity, key=THROWAWAY_KEY)


def _verify(raw, hdrs, at=T0, state=None, n=0, cfg=None):
    return V.verify(raw, hdrs, cfg=cfg or _cfg(), received_at=at, state=state or V.ReplayState(), requests_last_minute=n)


@pytest.mark.parametrize("delta,ok,flag", [
    (-601, False, None), (-600, True, None), (-1, True, None), (0, True, None), (60, True, False), (61, True, True),
    (600, True, True), (601, False, None)])
def test_c6_r0_sent_at_skew_boundaries(delta, ok, flag):
    raw, hdr = signed(body(sent_at=fmt(T0 + timedelta(seconds=delta))))
    v = _verify(raw, hdr)
    assert v.accepted is ok
    if not ok:
        assert v.reason == "CLOCK_SKEW" and v.reading is None and v.state == V.ReplayState()
    elif flag is not None:
        assert ("CLOCK_AHEAD" in v.reading.flags) is flag


def test_c7_a_clock_skewed_push_does_not_advance_replay_state(tmp_path):
    raw1, hdr1 = signed(body(seq=5, sent_at=fmt(T0)))
    v1 = _verify(raw1, hdr1)
    assert v1.accepted
    raw2, hdr2 = signed(body(seq=6, sent_at=fmt(T0 - timedelta(hours=1))))
    v2 = _verify(raw2, hdr2, state=v1.state)
    assert not v2.accepted and v2.reason == "CLOCK_SKEW" and v2.state == v1.state
    raw3, hdr3 = signed(body(seq=6, sent_at=fmt(T0 + SEC)))
    assert _verify(raw3, hdr3, at=T0 + SEC, state=v2.state).accepted


# ============================================================================================================
# R0 rig: sender -> receiver -> adapter, injected clocks, tmp_path only
# ============================================================================================================
class Rig:
    def __init__(self, root: Path):
        root.mkdir(parents=True, exist_ok=True)
        (root / "ha").mkdir()
        (root / "rx").mkdir()
        self.base = make_base(root / "ha")
        self.t = make_trial(root / "rx")
        self.gate = fixture_gate(root / "gate.json")
        self.clock = DualClock(T0)
        self.rx = Receiver.from_config(self.t["cfg_path"], clock=self.clock)
        self.adapter = None

    def sender(self, kind, state, when):
        op = FakeOpener()
        err = io.StringIO()
        code = push.main([kind, ENTITY, state], base_dir=self.base, clock=lambda: when, opener=op, out=io.StringIO(), err=err)
        if code != 0 or not op.calls:
            return None
        req, _ = op.calls[0]
        hdr = {k.lower(): v for k, v in req.header_items()}["x-guppi-r0-sig"]
        return req.data, [hdr]

    def deliver(self, raw, hdrs, recv):
        if recv >= self.clock.wall:
            self.clock.mono += (recv - self.clock.wall).total_seconds()
            self.clock.wall = recv
        return self.rx.handle(raw, hdrs, received_at=recv)

    def push(self, state, at, kind="change"):
        sent = self.sender(kind, state, at)
        assert sent is not None
        return sent, self.deliver(sent[0], sent[1], at)

    def restart_receiver(self):
        self.rx.close()
        self.rx = Receiver.from_config(self.t["cfg_path"], clock=self.clock)

    def start_adapter(self):
        self.clock.set(self.clock.wall)
        self.adapter = Adapter(self.t["trial"], clock=self.clock, monotonic=self.clock.monotonic, gate_path=self.gate)
        self.adapter.start()

    def answer(self, now):
        if self.adapter is None:
            self.start_adapter()
        if now >= self.clock.wall:
            self.clock.mono += (now - self.clock.wall).total_seconds()
        self.clock.wall = now
        return self.adapter.answer(now=now)

    def restart_adapter(self):
        if self.adapter is not None:
            self.adapter.close()
        self.adapter = None

    def rows(self):
        return inbox_rows(self.t["inbox"])

    def close(self):
        self.rx.close()
        if self.adapter is not None:
            self.adapter.close()


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path / "rig")
    yield r
    r.close()


def r0_lines(expl):
    return [] if isinstance(expl, str) else list(expl.lines)


def r0_tids(expl):
    return [ln.template for ln in r0_lines(expl)]


def r0_media(expl):
    for ln in r0_lines(expl):
        if ln.template == "OBS_R0_MEDIA":
            m = re.search(r'reports "([a-z_]+)"', ln.text)
            return m.group(1) if m else None
    return None


def r0_never_power(expl):
    if isinstance(expl, str):
        assert "probably on" not in expl and not re.search(r"\b(is|are) (on|off)\b", expl)
        return
    r0_answers.conforms(expl)
    for ln in expl.lines:
        b = bare(ln.text).lower()
        if ln.kind == "OBSERVED":
            assert not re.search(r"\b(is|are|was) (on|off)\b", b), ln.text
        if "probably on" in b or "may be on" in b:
            assert ln.kind == "INFERRED", ln.text


def fingerprint(expl):
    return expl if isinstance(expl, str) else tuple((ln.template, ln.text) for ln in expl.lines)


# ============================================================================================================
# (B cont.) R0 flapping, heartbeat bursts, duplicate pushes
# ============================================================================================================
def test_b6_r0_flapping_cast_session_answer_follows_the_latest_accepted_push(rig):
    now = T0
    for k, v in enumerate(FLAP):
        now = T0 + 20 * k * SEC
        assert rig.push(v, now)[1].accepted
        expl = rig.answer(now + 5 * SEC)
        assert r0_media(expl) == v
        r0_never_power(expl)
    assert [r["state"] for r in rig.rows()] == FLAP


def test_b7_r0_heartbeat_burst_and_duplicate_pushes_do_not_change_the_answer(rig):
    rig.push("playing", T0)
    sent, res = rig.push("playing", T0 + 20 * SEC, kind="heartbeat")
    assert res.accepted
    n = len(rig.rows())
    for k in range(5):
        dup = rig.deliver(sent[0], sent[1], T0 + (21 + k) * SEC)
        assert not dup.accepted and dup.reason == "REPLAY"
    assert len(rig.rows()) == n == 2
    expl = rig.answer(T0 + 30 * SEC)
    assert r0_media(expl) == "playing"
    assert "since 2026-11-18T20:09:00Z" in expl.lines[0].text
    r0_never_power(expl)


def test_b8_r0_rate_limit_drops_a_burst_beyond_the_limit_without_storing(rig):
    accepted = 0
    for k in range(40):
        raw, hdr = signed(body(seq=k + 1, state=MEDIA_STATES[k % 4], sent_at=fmt(T0 + k * SEC / 10)))
        res = rig.deliver(raw, hdr, T0 + k * SEC / 10)
        if res.accepted:
            accepted += 1
        else:
            assert res.reason == "RATE"
    assert accepted == 30          # RATE_PER_MINUTE: the 31st..40th request in the trailing minute is RATE
    assert len(rig.rows()) == accepted
    r0_never_power(rig.answer(T0 + 10 * SEC))


# ============================================================================================================
# (D) Restart recovery
# ============================================================================================================
def test_d1_receiver_restart_keeps_rows_and_refuses_replayed_bodies(rig):
    sent = []
    for k, v in enumerate(["idle", "playing", "paused"]):
        s, res = rig.push(v, T0 + k * MIN)
        assert res.accepted
        sent.append(s)
    before = rig.rows()
    rig.restart_receiver()
    for s in sent:
        res = rig.deliver(s[0], s[1], T0 + 4 * MIN)
        assert not res.accepted and res.reason == "REPLAY"
    assert rig.rows() == before
    _, res = rig.push("playing", T0 + 5 * MIN)
    assert res.accepted and len(rig.rows()) == 4
    expl = rig.answer(T0 + 6 * MIN)
    assert r0_media(expl) == "playing"
    r0_never_power(expl)


def test_d2_adapter_restart_answers_the_same_as_before(rig):
    rig.push("playing", T0)
    rig.push("paused", T0 + MIN)
    first = fingerprint(rig.answer(T0 + 2 * MIN))
    rig.restart_adapter()
    again = fingerprint(rig.answer(T0 + 2 * MIN))
    assert first == again
    rig.restart_receiver()
    rig.restart_adapter()
    assert fingerprint(rig.answer(T0 + 2 * MIN)) == first


def test_d3_multi_restart_continuity_with_interleaved_pushes_and_heartbeats(rig):
    seq = [("playing", "change"), ("playing", "heartbeat"), ("paused", "change"), ("playing", "change"),
           ("playing", "heartbeat"), ("idle", "change")]
    expected = []
    for k, (v, kind) in enumerate(seq):
        at = T0 + k * 2 * MIN
        assert rig.push(v, at, kind=kind)[1].accepted
        if k % 2 == 1:
            rig.restart_receiver()
            rig.restart_adapter()
        expl = rig.answer(at + MIN)
        assert r0_media(expl) == v
        r0_never_power(expl)
        expected.append(v)
    assert [r["state"] for r in rig.rows()] == expected


CORRUPT_PRESTART = [b"[1,2]\n", b"null\n", b'{"state": \n', b'"playing"\n', b"42\n", b"{}\n"]


@pytest.mark.parametrize("bad", CORRUPT_PRESTART)
def test_d4_prestart_corrupt_lines_are_purged_at_adapter_start_without_losing_valid_history(rig, bad):
    rig.push("idle", T0)
    rig.push("playing", T0 + MIN)
    rig.rx.close()
    p = rig.t["inbox"]
    p.write_bytes(bad + p.read_bytes() + bad)
    os.chmod(p, 0o600)
    expl = rig.answer(T0 + 2 * MIN)
    assert r0_media(expl) == "playing"
    r0_never_power(expl)
    kept = [json.loads(x) for x in p.read_text().splitlines() if x]
    assert [r["state"] for r in kept] == ["idle", "playing"]


def test_d5_corrupt_line_present_before_a_later_receiver_append_is_dropped_and_history_kept(rig):
    rig.push("idle", T0)
    rig.push("playing", T0 + MIN)
    p = rig.t["inbox"]
    with p.open("ab") as f:
        f.write(b"{broken\n")
    _, res = rig.push("paused", T0 + 2 * MIN)
    assert res.accepted
    assert [r["state"] for r in rig.rows()] == ["idle", "playing", "paused"]
    rig.restart_receiver()
    expl = rig.answer(T0 + 3 * MIN)
    assert r0_media(expl) == "paused"


def test_d6_rows_older_than_retention_are_purged_on_receiver_restart(rig):
    rig.push("playing", T0)
    rig.restart_receiver()
    later = T0 + timedelta(hours=49)
    rig.clock.mono += (later - rig.clock.wall).total_seconds()
    rig.clock.wall = later
    rig.restart_receiver()
    rig.rx.purge(later)
    assert rig.rows() == []
    expl = rig.answer(later + MIN)
    assert r0_media(expl) is None
    r0_never_power(expl)


@pytest.mark.parametrize("tail", [b'{"entity_id":"media_player.example_tv","state":"pau', b'{"state":', b'{'])
def test_d7_truncated_partial_last_line_before_start_is_purged_and_history_kept(rig, tail):
    """Mid-write crash: the inbox ends in a partial JSON line with no newline.  Adapter start purges it, keeps valid history."""
    rig.push("idle", T0)
    rig.push("playing", T0 + MIN)
    rig.rx.close()
    p = rig.t["inbox"]
    good = p.read_bytes()
    p.write_bytes(good + tail)
    os.chmod(p, 0o600)
    expl = rig.answer(T0 + 2 * MIN)
    assert r0_media(expl) == "playing"
    r0_never_power(expl)
    assert [json.loads(x)["state"] for x in p.read_text().splitlines() if x] == ["idle", "playing"]


def test_d8_truncated_last_line_before_a_later_receiver_append_does_not_merge_rows(rig):
    rig.push("idle", T0)
    rig.push("playing", T0 + MIN)
    p = rig.t["inbox"]
    p.write_bytes(p.read_bytes() + b'{"entity_id":"media_player.example_tv","state":"pau')
    _, res = rig.push("paused", T0 + 2 * MIN)
    rig.rx.close()
    rows = [json.loads(x) for x in p.read_text().splitlines() if x and _is_obj(x)]
    assert res.accepted
    assert [r["state"] for r in rows][-1] == "paused" and "playing" in [r["state"] for r in rows]
    expl = rig.answer(T0 + 3 * MIN)
    assert r0_media(expl) == "paused"
    r0_never_power(expl)


def _is_obj(line):
    try:
        return isinstance(json.loads(line), dict)
    except ValueError:
        return False


@pytest.mark.parametrize("back_min", [5, 30])
def test_d9_backwards_clock_jump_across_restart_never_shows_future_rows_as_current(rig, back_min):
    rig.push("playing", T0)
    rig.push("paused", T0 + MIN)
    rig.answer(T0 + 2 * MIN)
    rig.rx.close()
    rig.restart_adapter()
    back = T0 - timedelta(minutes=back_min)
    rig.clock.wall = back
    rig.rx = Receiver.from_config(rig.t["cfg_path"], clock=rig.clock)
    if back_min <= 10:
        assert [x["state"] for x in rig.rows()] == ["playing", "paused"]  # within AHEAD_MAX: history survives the jump
    else:
        # Observed: receiver start purges rows dated more than AHEAD_MAX (10 min) ahead of its clock, so a backwards clock
        # jump larger than 10 min erases retained history.  Recorded as a limitation for review, not asserted as intended.
        assert rig.rows() == []
    expl = rig.answer(back + SEC)
    assert r0_media(expl) is None and "UNK_R0_NO_CURRENT" in r0_tids(expl)  # rows received "in the future" are not current
    r0_never_power(expl)
    raw, hdr = rig.sender("change", "idle", back)
    assert rig.deliver(raw, hdr, back).accepted
    expl = rig.answer(back + 2 * SEC)
    assert r0_media(expl) == "idle"
    r0_never_power(expl)
    rig.clock.mono += (T0 + 3 * MIN - rig.clock.wall).total_seconds()
    rig.clock.wall = T0 + 3 * MIN
    expl = rig.answer(T0 + 3 * MIN)
    r0_never_power(expl)


def test_d10_rate_limit_window_is_in_memory_and_resets_on_receiver_restart(rig):
    """Observed behavior, recorded as a limitation: the 30/min window lives in memory (receiver.py), so a restart clears it.
    Replay protection itself survives the restart (persisted replay state)."""
    sent = []
    reasons = []
    for k in range(35):
        raw, hdr = signed(body(seq=k + 1, sent_at=fmt(T0 + k * SEC / 10)))
        sent.append((raw, hdr))
        reasons.append(rig.deliver(raw, hdr, T0 + k * SEC / 10).reason)
    assert reasons.count(None) == 30 and reasons[-1] == "RATE"
    rig.restart_receiver()
    raw, hdr = sent[0]               # an accepted body
    replay = rig.deliver(raw, hdr, T0 + 4 * SEC)
    assert not replay.accepted and replay.reason == "REPLAY"
    raw2, hdr2 = signed(body(seq=100, sent_at=fmt(T0 + 4 * SEC)))
    fresh = rig.deliver(raw2, hdr2, T0 + 4 * SEC)
    assert fresh.accepted            # window reset: documented limitation, not a replay hole
    assert len(rig.rows()) == 31


# ============================================================================================================
# (E) Malformed inputs and deterministic seeded fuzzing
# ============================================================================================================
SIGNED_BAD = [
    (b"not json", "NOT_JSON"), (b"[]", "KEYS"), (b"null", "KEYS"), (b"{}", "KEYS"),
    (b'{"format":"guppi.ha-tv-push/2"}', "KEYS"),
    (b"\xff\xfe", "NOT_JSON"), (b'{"a":NaN}', "NOT_JSON"),
]


@pytest.mark.parametrize("raw,reason", SIGNED_BAD)
def test_e1_signed_malformed_bodies_are_dropped_with_the_closed_reason(raw, reason):
    v = _verify(raw, sign(raw))
    assert not v.accepted and v.reason == reason and v.state == V.ReplayState()


@pytest.mark.parametrize("hdrs", [[], ["v1=" + "0" * 64], ["V1=" + "a" * 64], ["v1=abc"], ["x", "y"], [None], [b"v1=" + b"a" * 64]])
def test_e2_malformed_signature_headers_fail_closed(hdrs):
    raw, good = signed(body())
    v = _verify(raw, hdrs)
    assert not v.accepted and v.reason in ("SIG_HEADER", "BAD_SIG")


@pytest.mark.parametrize("field,value", [("seq", True), ("seq", -1), ("seq", "1"), ("seq", 2 ** 53), ("epoch", "zz"),
                                         ("kind", "other"), ("sent_at", "2026-11-18T20:09:00Z"), ("sent_at", 5),
                                         ("state", 1), ("entity_id", None)])
def test_e3_strict_types_in_verify(field, value):
    raw, hdr = signed(body(**{field: value}))
    v = _verify(raw, hdr)
    assert not v.accepted and v.reason in V.REASONS and v.reading is None


def test_e4_rate_and_kill_take_precedence_over_parsing():
    raw = b"garbage"
    assert _verify(raw, [], n=30).reason == "RATE"
    assert V.verify(raw, [], cfg=_cfg(), received_at=T0, state=V.ReplayState(), requests_last_minute=99,
                    killed=True).reason == "KILLED"


def test_e5_oversized_body_is_too_large():
    raw = b"{" + b" " * 2000 + b"}"
    assert _verify(raw, sign(raw)).reason == "TOO_LARGE"


@pytest.mark.parametrize("state,expected", [("playing", "playing"), ("paused", "paused"), ("standby", "other"),
                                            ("unavailable", None), ("unknown", None), ("PLAYING", None), ("", None),
                                            (None, None), (5, None)])
def test_e6_payload_normalize_state(state, expected):
    assert P.normalize_state(state) == expected


@pytest.mark.parametrize("text", ["2026-11-18T20:09:00.000000Z", "2026-11-18T20:09:00Z"])
def test_e7_payload_parse_utc_accepts_both_forms(text):
    assert P.parse_utc(text) == T0


@pytest.mark.parametrize("text", ["2026-11-18T20:09:00", "yesterday", "2026-11-18T14:09:00-06:00", ""])
def test_e8_payload_parse_utc_rejects_non_utc(text):
    with pytest.raises(ValueError):
        P.parse_utc(text)


@pytest.mark.parametrize("raw", [b"[]", b"not json", b"\xff"])
def test_e9_payload_declared_version_is_none_for_non_objects(raw):
    assert P.InboxParser().declared_version(raw) is None


def test_e10_payload_parser_never_turns_an_unlisted_or_bad_state_into_playing():
    p = P.InboxParser()
    for state in ("standby", "on", "off"):
        out = p.parse(json.dumps({"state": state, "received_at": fmt(T0)}).encode())
        assert [c.value for c in out.claims] == ["other"]
    for state in ("PLAYING", 7, None):
        assert p.parse(json.dumps({"state": state, "received_at": fmt(T0)}).encode()).claims == ()


MALFORMED_SNAPSHOTS = [b"", b"null", b"[]", b"{", b'{"format": 1}', b"\xff\xfe", b'{"format":"guppi.sim-ha-snapshot/1"}',
                       json.dumps({"format": "guppi.sim-ha-snapshot/1", "states": "playing"}).encode()]


@pytest.mark.parametrize("bad", MALFORMED_SNAPSHOTS)
def test_e11_malformed_snapshots_are_refused_and_never_change_the_household_answer(tmp_path, bad):
    good = [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_LOAD, "off", h.at(0))], sid="a"))]
    base = is_on(build(tmp_path / "base", good))
    s = build(tmp_path / "bad", good + [(h.at(8), bad)])
    assert s.steps[1].refused is not None and s.steps[1].ingested == ()
    after = is_on(s)
    assert after.short.template == base.short.template == "HH_SHORT_CONFLICT"
    assert "NOTE_REFUSED" in tids(after)


def _stamp(t) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def refused_only_stamps(scene) -> set:
    """Receipt stamps (second precision, as change lines print them) that belong only to refused steps.  A backwards refusal can
    share its stamp with an accepted snapshot, so shared stamps are not evidence that a refused step produced a change."""
    accepted = {_stamp(x.received_at) for x in scene.steps if x.refused is None}
    return {_stamp(x.received_at) for x in scene.steps if x.refused is not None} - accepted


def assert_no_change_from_refused_step(scene, ch, refused_only):
    for x in ch.lines:
        if x.template.startswith("HH_CHG_"):
            assert not any(t in x.text for t in refused_only), x.text


FUZZ_SEEDS = list(range(32))


def _household_schedule(rng):
    sched, t = [], 0.0
    last_receipt = None
    for k in range(rng.randint(4, 12)):
        t += rng.choice([1, 2, 5, 30, 90, 150])
        receipt = t
        if rng.random() < 0.12 and last_receipt is not None:
            receipt = max(0.0, last_receipt - rng.choice([1, 3]))
        last_receipt = max(last_receipt or 0.0, receipt)
        roll = rng.random()
        if roll < 0.08:
            sched.append((h.at(receipt), d3.bad()))
            continue
        obs = t - rng.choice([0, 0, 1, 10, 200, 1000])
        if rng.random() < 0.05:
            obs = t + rng.choice([30, 3600, 90000])
        states = []
        if rng.random() < 0.9:
            states.append(st(TV_MEDIA, rng.choice(MEDIA_STATES + ("unavailable", "standby")), h.at(obs)))
        if rng.random() < 0.5:
            states.append(st(PLUG_LOAD, rng.choice(["on", "off", "unavailable"]), h.at(obs)))
        if rng.random() < 0.3:
            states.append(st(TV_POWER, rng.choice(["on", "off"]), h.at(obs)))
        if rng.random() < 0.4:
            states.append(st(PLUG_DRAW, rng.choice(["0", "5", "80", "120"]), h.at(obs)))
        states.append(st(LAMP_C, rng.choice(["on", "off"]), h.at(t)))
        if rng.random() < 0.3:
            states.append(st(LAMP_E, rng.choice(["on", "off"]), h.at(t)))
        if rng.random() < 0.2:
            states.append(st(LOCK, rng.choice(["locked", "unlocked"]), h.at(t)))
        sched.append((h.at(receipt), snap(states, sid=f"s{k}")))
    return sched, t


@pytest.mark.parametrize("seed", FUZZ_SEEDS)
def test_e12_seeded_household_stress_fuzz(tmp_path, seed):
    rng = random.Random(seed)
    sched, end = _household_schedule(rng)
    s = build(tmp_path, sched)
    power_reported = set()
    for _, payload in sched:
        try:
            doc = json.loads(payload)
        except ValueError:
            continue
        for row in doc.get("states", []) if isinstance(doc, dict) else []:
            if isinstance(row, dict) and row.get("entity_id") in (PLUG_LOAD, TV_POWER, PLUG_DRAW):
                power_reported.add(row.get("entity_id"))
    for dt in (0, 1, 30, 121, 300):
        now = h.at(end + dt)
        ans = is_on(s, now=now)
        pb = power_never_known_without_power_source(s, now)
        if not power_reported:
            assert pb.status is not Status.KNOWN, (seed, dt, pb)
            assert ans.short.template not in ("HH_SHORT_REPORTED", "HH_SHORT_REPORTED_UNCERTAIN"), (seed, dt)
        for res in ("lamp_c", "lamp_e"):
            is_on(s, res, now=now)
        for rm in ("living room", "bedroom", "kitchen"):
            ch = room(s, rm, h.at(0), now)
            assert_no_change_from_refused_step(s, ch, refused_only_stamps(s))
            t = tids(ch)
            for i, x in enumerate(t):
                if x.startswith("HH_CHG_") and ch.lines[i].subject is not None and ch.lines[i].subject[1] == "media_state":
                    assert t[i + 1] == "HH_NOTE_MEDIA"


R0_FUZZ_SEEDS = list(range(12))


@pytest.mark.parametrize("seed", R0_FUZZ_SEEDS)
def test_e13_seeded_r0_pipeline_fuzz_with_restarts_and_malformed_pushes(tmp_path, seed):
    rng = random.Random(10_000 + seed)
    r = Rig(tmp_path / f"fz{seed}")
    try:
        now, accepted, history = T0, 0, []
        last_state, last_arrival = None, None
        for _ in range(rng.randint(6, 12)):
            now = now + timedelta(seconds=rng.randint(5, 200))
            state = rng.choice(MEDIA_STATES + ("standby",))
            sent = r.sender(rng.choice(["change", "heartbeat"]), state, now)
            assert sent is not None
            raw, hdr = sent
            roll = rng.random()
            if roll < 0.1:
                hdr = ["v1=" + hdr[0][3:-1] + ("0" if hdr[0][-1] != "0" else "1")]
            elif roll < 0.2:
                raw = raw[:-1] + b" " + raw[-1:] if raw.endswith(b"}") else raw + b" "
            elif roll < 0.28:
                doc = dict(json.loads(raw), sent_at=fmt(now + timedelta(minutes=rng.choice([-20, 20]))))
                raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
                hdr = sign(raw)
            elif roll < 0.36 and history:
                raw, hdr = rng.choice(history)
            res = r.deliver(raw, hdr, now)
            if res.accepted:
                accepted += 1
                history.append((raw, hdr))
                last_state, last_arrival = r.rows()[-1]["state"], now
            assert len(r.rows()) == accepted
            if rng.random() < 0.25:
                r.restart_receiver()
            expl = r.answer(now + SEC)
            r0_never_power(expl)
            shown = r0_media(expl)
            if shown is not None:
                assert shown in MEDIA_STATES + ("other",)
            if last_state is not None and (now + SEC) - last_arrival <= timedelta(minutes=12) \
                    and "POST_WAKE" not in json.dumps(r.rows()[-1].get("flags", [])):
                expected = last_state if last_state in MEDIA_STATES + ("other",) else None
                assert shown == expected, (seed, shown, last_state)
            if "INF_MEDIA_ON" in r0_tids(expl):
                assert shown == "playing"
            if rng.random() < 0.25:
                before = fingerprint(expl)
                r.restart_adapter()
                assert fingerprint(r.answer(now + SEC)) == before
        assert len(r.rows()) == accepted
    finally:
        r.close()

def test_e14_same_seq_with_different_bytes_is_replay():
    raw1, hdr1 = signed(body(seq=5, state="playing", sent_at=fmt(T0)))
    v1 = _verify(raw1, hdr1)
    assert v1.accepted
    raw2, hdr2 = signed(body(seq=5, state="paused", sent_at=fmt(T0)))
    v2 = _verify(raw2, hdr2, at=T0 + SEC, state=v1.state)
    assert not v2.accepted and v2.reason == "REPLAY" and v2.state == v1.state


def test_e15_identical_body_replayed_within_the_window_is_replay_even_with_a_higher_seq():
    raw, hdr = signed(body(seq=5, sent_at=fmt(T0)))
    v1 = _verify(raw, hdr)
    assert v1.accepted
    v2 = _verify(raw, hdr, at=T0 + SEC, state=v1.state)
    assert not v2.accepted and v2.reason == "REPLAY"


def test_e16_duplicate_json_keys_are_not_json():
    raw, _ = signed(body(seq=3, state="playing", sent_at=fmt(T0)))
    dup = raw[:-1] + b',"state":"paused"}'
    v = _verify(dup, sign(dup))
    assert not v.accepted and v.reason == "NOT_JSON"


def test_e17_an_old_body_replayed_after_a_sender_epoch_reset_is_caught_by_the_digest_window():
    """After SEQ_RESET the seq check alone would accept the old epoch's body again; only the seen-digest window refuses it."""
    raw1, hdr1 = signed(body(seq=5, sent_at=fmt(T0)))
    v1 = _verify(raw1, hdr1)
    assert v1.accepted
    raw2, hdr2 = signed(body(seq=1, epoch="fedcba9876543210", sent_at=fmt(T0 + SEC)))
    v2 = _verify(raw2, hdr2, at=T0 + SEC, state=v1.state)
    assert v2.accepted and "SEQ_RESET" in v2.reading.flags
    v3 = _verify(raw1, hdr1, at=T0 + 2 * SEC, state=v2.state)
    assert not v3.accepted and v3.reason == "REPLAY" and v3.state == v2.state
