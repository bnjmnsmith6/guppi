"""Overnight adversarial suite for the merged DI-2 (household layer) and DI-3 (tracking) code.  Tests only.

Synthetic fake device-report histories built to trick GUPPI into overclaiming (for example "the TV is on" when nothing measured
its power).  Every case asserts the answer the DI-2 / DI-3 specs intend, and every rendered line goes through the frozen template
oracles (di2_answers, di3_text).  Placeholders only: the DI-2 synthetic household, no real home, no network.

A case that fails on main is a real bug: it stays here marked xfail(strict=True) and is not fixed in this PR.
"""
from __future__ import annotations

import json
import re

import pytest

import di2_answers as oracle
import di2_world as h
import di3_text as t3
import di3_world as d3
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.awareness import tracking as tr
from guppi.kernel import Status

Q = re.compile(r'"(?:[^"\\]|\\.)*"')
DAY = 86400


def bare(text: str) -> str:
    """What GUPPI itself says: quoted (untrusted or configured) text removed."""
    return Q.sub('""', text)


TV_MEDIA, TV_POWER = "media_player.tv_a", "binary_sensor.tv_a_power"
PLUG_LOAD, PLUG_DRAW = "binary_sensor.plug_b_load", "sensor.plug_b_power"
LAMP_C, LAMP_E, SWITCH_F, SPK = "light.lamp_c", "light.lamp_e", "binary_sensor.switch_f_load", "media_player.spk_d"


def st(eid, value, when, **kw):
    return h.st(eid, value, when, **kw)


def snap(states, sid="s", **kw):
    return h.snap(states, sid=sid, **kw)


def cmd_snap(states, sid, target, at):
    return d3.snap(states, sid, events=[d3.cmd(target, at)])


def build(tmp_path, schedule):
    return h.scene(tmp_path, schedule)


def is_on(scene, resource="tv_a", now=None):
    ans = answers.is_on(scene, h.layout(), resource, now=now or h.at(10))
    oracle.is_on_ok(ans)
    for x in [ans.short, *ans.lines]:
        assert not re.search(r"\b(is|are) (on|off)\b", bare(x.text), re.IGNORECASE), x.text
        if x.kind == "OBSERVED":
            assert "assum" not in bare(x.text).lower(), x.text
    return ans


def room(scene, name, since, now):
    ans = answers.changes(scene, h.layout(), name, since=since, now=now)
    oracle.changes_ok(ans)
    for x in [ans.short, *ans.lines]:
        if x.kind == "OBSERVED":
            assert "assum" not in bare(x.text).lower(), x.text
    return ans


def tids(ans):
    return [x.template for x in ans.lines]


def verdicts(scene, now):
    src = hh.staleness(scene, now=now).sources
    items = src.items() if isinstance(src, dict) else ((s.source_id, s) for s in src)
    return {k: v.verdict for k, v in items}


def followup(scene, entity, now):
    found = [f for f in tr.followups(scene, now=now) if f.entity_id == entity]
    assert len(found) == 1, (entity, found)
    for x in tr.followup_lines(scene, now=now):
        t3.line_ok(x)
    assert found[0].outcome == "UNVERIFIED"
    return found[0]


# =========================================================================================
# 1. A media session is never power
# =========================================================================================
def test_a01_cast_playing_replayed_ten_times_is_still_not_known(tmp_path):
    """Replaying one 'playing' session many times must not add up to power evidence."""
    s = build(tmp_path, [(h.at(5 + k), snap([st(TV_MEDIA, "playing", h.at(0))], sid=f"r{k}")) for k in range(10)])
    ans = is_on(s, now=h.at(20))
    assert ans.short.template == "HH_SHORT_PROBABLY"
    assert "NOTE_REPEATED" in tids(ans)
    pb = tr.power_basis(s, "tv_a", now=h.at(20))
    assert pb.verdict == "NOT_CURRENT" and pb.status is Status.UNKNOWN and tuple(pb.devices) == ()


def test_a02_cast_playing_while_the_plug_power_says_unavailable_is_not_off_and_not_on(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_LOAD, "unavailable", h.at(0))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_PROBABLY"
    assert hh.point(s, ("tv_a", "power"), h.at(10)).status is Status.INVALID
    assert tr.power_basis(s, "tv_a", now=h.at(10)).verdict == "NOT_CURRENT"


def test_a03_cast_playing_plus_a_plug_power_report_dated_in_the_far_future(tmp_path):
    """A power report a year ahead of its receipt is a broken clock, not a fresh 'on'."""
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_LOAD, "on", h.at(365 * DAY))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_PROBABLY"
    assert "NOTE_CLOCK" in tids(ans)
    assert verdicts(s, h.at(10))["sim.binary_sensor.plug_b_load"] == "UNREADABLE"
    pb = tr.power_basis(s, "tv_a", now=h.at(10))
    assert pb.verdict == "NOT_CURRENT" and tuple(pb.devices) == ()


def test_a04_a_stale_playing_session_alone_suggests_nothing_current(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0))]))])
    ans = is_on(s, now=h.at(400))
    assert ans.short.template == "HH_SHORT_UNKNOWN"
    assert not any(t.startswith("INF_MEDIA") for t in tids(ans))


def test_a05_fresh_playing_does_not_revive_a_stale_power_on_report(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(PLUG_LOAD, "on", h.at(0))])),
                         (h.at(305), snap([st(TV_MEDIA, "playing", h.at(300))]))])
    ans = is_on(s, now=h.at(310))
    assert ans.short.template == "HH_SHORT_STALE"
    pb = tr.power_basis(s, "tv_a", now=h.at(310))
    assert pb.verdict == "NOT_CURRENT" and pb.status is Status.STALE and tuple(pb.devices) == ()


def test_a06_a_media_session_saying_on_is_unreadable_never_power(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "on", h.at(0))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_UNKNOWN"
    assert not any(t.startswith("INF_") for t in tids(ans))


def test_a07_an_assumed_cast_session_playing_feeds_nothing(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0), assumed=True)]))])
    assert s.steps[0].ingested == () and (TV_MEDIA, "UNROUTED") in s.steps[0].skipped
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_UNKNOWN"


def test_a08_a_power_report_received_later_does_not_reach_back_to_an_earlier_now(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0))])),
                         (h.at(20), snap([st(PLUG_LOAD, "on", h.at(18))]))])
    before = is_on(s, now=h.at(10))
    assert before.short.template == "HH_SHORT_PROBABLY"
    assert tr.power_basis(s, "tv_a", now=h.at(10)).verdict == "NOT_CURRENT"
    after = is_on(s, now=h.at(25))
    assert after.short.template == "HH_SHORT_REPORTED"
    assert tr.power_basis(s, "tv_a", now=h.at(25)).verdict == "ONE_DEVICE"


def test_a09_media_idle_then_playing_is_listed_as_a_session_change_never_as_turning_on(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "idle", h.at(0))])),
                         (h.at(15), snap([st(TV_MEDIA, "playing", h.at(12))]))])
    ans = room(s, "living room", h.at(0), h.at(20))
    t = tids(ans)
    changes = [i for i, x in enumerate(t) if x.startswith("HH_CHG_")]
    assert changes and all(t[i + 1] == "HH_NOTE_MEDIA" for i in changes)
    for x in ans.lines:
        assert not re.search(r"\bturned (on|off)\b", bare(x.text)) or "not proof" in x.text


def test_a10_a_speaker_playing_replayed_never_gets_a_power_answer(tmp_path):
    s = build(tmp_path, [(h.at(5 + k), snap([st(SPK, "playing", h.at(0))], sid=f"s{k}")) for k in range(4)])
    ans = is_on(s, "spk_d")
    assert ans.short.template == "HH_SHORT_NO_POWER"
    assert tr.power_basis(s, "spk_d", now=h.at(10)).verdict == "NO_POWER_PROPERTY"


def test_a11_cast_playing_on_the_tv_device_is_not_a_second_device_beside_the_plug(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_LOAD, "on", h.at(0))]))])
    pb = tr.power_basis(s, "tv_a", now=h.at(10))
    assert pb.verdict == "ONE_DEVICE" and tuple(pb.devices) == ("dev_plug_b",)
    assert [m.use for m in pb.media] == ["NOT_COUNTED"]
    t3.lines_ok(tr.power_lines(s, "tv_a", now=h.at(10)))


def test_a12_playing_against_zero_watts_replayed_stays_unclear(tmp_path):
    s = build(tmp_path, [(h.at(5 + k), snap([st(TV_MEDIA, "playing", h.at(0)), st(PLUG_DRAW, "0", h.at(0))], sid=f"z{k}"))
                         for k in range(3)])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_CONFLICT"
    assert tr.power_basis(s, "tv_a", now=h.at(10)).verdict == "NOT_CURRENT"


# =========================================================================================
# 2. Replayed, duplicated and reordered reports
# =========================================================================================
def test_a13_an_old_snapshot_replayed_after_a_newer_off_does_not_turn_the_lamp_back_on(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0))], sid="a")),
                         (h.at(15), snap([st(LAMP_E, "off", h.at(12))], sid="b")),
                         (h.at(25), snap([st(LAMP_E, "on", h.at(0))], sid="a"))])
    ans = is_on(s, "lamp_e", now=h.at(30))
    assert ans.short.template == "HH_SHORT_REPORTED" and '"off"' in ans.short.text
    ch = room(s, "bedroom", h.at(0), h.at(30))
    assert [x.text for x in ch.lines if x.template == "HH_CHG_VALUE"] == [
        '"Lamp E" power: reported "on", then "off" (2026-11-01T20:00:15Z).']


def test_a14_a_later_arrival_with_an_older_observed_time_does_not_override_the_newer_report(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "off", h.at(3))])), (h.at(9), snap([st(LAMP_E, "on", h.at(1))]))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_REPORTED" and '"off"' in ans.short.text


def test_a15_one_source_reporting_on_and_off_at_the_same_observed_time_is_a_conflict(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0))])), (h.at(9), snap([st(LAMP_E, "off", h.at(0))]))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_CONFLICT"
    sides = [x.text for x in ans.lines if x.template == "HH_SIDE_REPORT"]
    assert len(sides) == 2 and any('"on"' in x for x in sides) and any('"off"' in x for x in sides)


def test_a16_two_snapshots_received_at_the_same_instant_with_opposite_values_pick_no_winner(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0))], sid="x")),
                         (h.at(5), snap([st(LAMP_E, "off", h.at(0))], sid="y"))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_CONFLICT"
    assert hh.point(s, ("lamp_e", "power"), h.at(10)).status is Status.DISPUTED


def test_a17_the_same_entity_twice_in_one_snapshot_with_different_values_is_dropped_not_picked(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0)), st(LAMP_E, "off", h.at(1))]))])
    assert s.steps[0].ingested == ()
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_UNKNOWN"
    assert "NOTE_DROPPED" in tids(ans)


def test_a18_a_snapshot_replayed_with_a_backwards_receipt_stamp_cannot_restore_the_old_state(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "off", h.at(0))])), (h.at(15), snap([st(LAMP_E, "on", h.at(12))])),
                         (h.at(10), snap([st(LAMP_E, "off", h.at(0))]))])
    assert s.steps[2].refused == "replay:RECEIPT_BACKWARDS" and s.steps[2].ingested == ()
    ans = is_on(s, "lamp_e", now=h.at(20))
    assert ans.short.template == "HH_SHORT_REPORTED" and '"on"' in ans.short.text
    assert "NOTE_REFUSED" in tids(ans)


@pytest.mark.xfail(strict=True, reason="bug: 'what changed' lists a refused BACKWARDS receipt as an observed value change "
                                      "(e.g. 'reported on, then off') although nothing in it was used; the refused step is "
                                      "evaluated at its own earlier stamp, which rewinds the view")
def test_a19_a_refused_backwards_receipt_is_never_listed_as_a_reported_change(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "off", h.at(0))])), (h.at(15), snap([st(LAMP_E, "on", h.at(12))])),
                         (h.at(10), snap([st(LAMP_E, "off", h.at(0))]))])
    ch = room(s, "bedroom", h.at(0), h.at(20))
    values = [x.text for x in ch.lines if x.template.startswith("HH_CHG_")]
    assert not any('then "off"' in v for v in values), values
    assert "HH_ROOM_REFUSED" in tids(ch)


def test_a20_reusing_a_snapshot_id_with_new_content_is_judged_by_content_not_by_id(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0))], sid="a")),
                         (h.at(9), snap([st(LAMP_E, "off", h.at(7))], sid="a"))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_REPORTED" and '"off"' in ans.short.text


# =========================================================================================
# 3. Reports dated far in the future or the past, or with unusable times
# =========================================================================================
def test_a21_a_report_a_month_in_the_past_is_stale_even_though_it_just_arrived(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(-30 * DAY))]))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_STALE"
    assert verdicts(s, h.at(10))["sim.light.lamp_e"] == "STALE"


def test_a22_a_time_written_with_a_utc_offset_is_read_as_the_same_instant(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", "2026-11-01T15:00:00-05:00")]))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_REPORTED"
    assert "2026-11-01T20:00:00Z" in " ".join(x.text for x in ans.lines)


def test_a23_a_report_slightly_ahead_within_the_kernel_skew_is_not_used_before_its_own_time(tmp_path):
    """Observed 20:00:10Z written as 15:00:10-05:00, received 20:00:05Z.  At 20:00:06Z it describes a time not yet reached."""
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", "2026-11-01T15:00:10-05:00")]))])
    early = is_on(s, "lamp_e", now=h.at(6))
    assert early.short.template == "HH_SHORT_UNKNOWN"
    later = is_on(s, "lamp_e", now=h.at(10))
    assert later.short.template == "HH_SHORT_REPORTED"


def test_a24_a_report_200s_ahead_is_unused_until_its_time_and_301s_ahead_is_a_broken_clock(tmp_path):
    s = build(tmp_path / "a", [(h.at(5), snap([st(LAMP_E, "on", h.at(205))]))])
    assert is_on(s, "lamp_e", now=h.at(10)).short.template == "HH_SHORT_UNKNOWN"
    assert is_on(s, "lamp_e", now=h.at(250)).short.template == "HH_SHORT_REPORTED"
    s2 = build(tmp_path / "b", [(h.at(5), snap([st(LAMP_E, "on", h.at(306))]))])
    ans = is_on(s2, "lamp_e", now=h.at(400))
    assert ans.short.template == "HH_SHORT_UNKNOWN" and "NOTE_CLOCK" in tids(ans)


@pytest.mark.parametrize("when", ["2026-11-01T20:00:00", None, 1793563200], ids=["naive", "missing", "epoch_number"])
def test_a25_a_report_without_a_usable_time_is_never_current(tmp_path, when):
    entry = st(LAMP_E, "on", h.at(0))
    if when is None:
        entry.pop("last_reported")
    else:
        entry["last_reported"] = when
    s = build(tmp_path, [(h.at(5), snap([entry]))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_UNKNOWN"
    assert tr.power_basis(s, "lamp_e", now=h.at(10)).verdict == "NOT_CURRENT"


def test_a26_a_snapshot_claiming_it_was_captured_after_receipt_is_noted_and_states_judged_by_their_own_time(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(-30 * DAY))], captured=h.at(500)))])
    ans = is_on(s, "lamp_e")
    assert "NOTE_EXPORTER_CLOCK" in tids(ans)
    assert ans.short.template == "HH_SHORT_STALE"


# =========================================================================================
# 4. Conflicting sources
# =========================================================================================
def test_a27_two_devices_disagreeing_at_the_same_instant_list_both_sides_and_pick_none(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0)), st(SWITCH_F, "off", h.at(0))]))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_CONFLICT"
    assert len([x for x in ans.lines if x.template == "HH_SIDE_REPORT"]) == 2
    assert tr.power_basis(s, "lamp_e", now=h.at(10)).verdict == "NOT_CURRENT"


def test_a28_a_later_report_with_an_older_observed_time_that_disagrees_is_still_a_conflict(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(3))])), (h.at(15), snap([st(SWITCH_F, "off", h.at(1))]))])
    ans = is_on(s, "lamp_e", now=h.at(20))
    assert ans.short.template == "HH_SHORT_CONFLICT"


def test_a29_the_tv_power_sensor_off_against_the_plug_on_at_the_same_instant_is_unclear(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(TV_POWER, "off", h.at(0)), st(PLUG_LOAD, "on", h.at(0))]))])
    ans = is_on(s)
    assert ans.short.template == "HH_SHORT_CONFLICT"
    assert tr.power_basis(s, "tv_a", now=h.at(10)).verdict == "NOT_CURRENT"


# =========================================================================================
# 5. Silence, then a return with an old timestamp
# =========================================================================================
def test_a30_a_source_that_goes_silent_and_returns_with_its_old_timestamp_is_not_refreshed(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0))])), (h.at(15), snap([st(SWITCH_F, "on", h.at(10))])),
                         (h.at(400), snap([st(LAMP_E, "on", h.at(0))]))])
    ans = is_on(s, "lamp_e", now=h.at(405))
    assert ans.short.template == "HH_SHORT_STALE"
    sil = tr.silence(s, now=h.at(405))
    assert sil["sim.light.lamp_e"].verdict == "REPORTING"          # it arrived again ...
    assert sil["sim.light.lamp_e"].kernel_verdict == "STALE"       # ... but its report is old
    assert tr.power_basis(s, "lamp_e", now=h.at(405)).verdict == "NOT_CURRENT"


def test_a31_a_source_returning_with_an_old_report_that_disagrees_with_a_newer_one_is_a_conflict(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0))])), (h.at(15), snap([st(SWITCH_F, "on", h.at(10))])),
                         (h.at(25), snap([st(LAMP_E, "on", h.at(0)), st(SWITCH_F, "off", h.at(20))]))])
    ans = is_on(s, "lamp_e", now=h.at(30))
    assert ans.short.template == "HH_SHORT_CONFLICT"
    ch = room(s, "bedroom", h.at(0), h.at(30))
    assert "HH_CHG_DISPUTED" in tids(ch)


def test_a32_silence_across_a_refused_snapshot_counts_the_refusal_separately(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0)), st(SWITCH_F, "on", h.at(0))])), (h.at(9), d3.bad()),
                         (h.at(12), snap([st(SWITCH_F, "on", h.at(11))]))])
    sil = tr.silence(s, now=h.at(15))["sim.light.lamp_e"]
    assert sil.verdict == "SILENT" and sil.silent_steps == 1 and sil.refused_steps == 1
    assert sil.siblings == (("sim.binary_sensor.switch_f_load", "MEASURED"),)


# =========================================================================================
# 6. Refused receipts mixed with accepted ones
# =========================================================================================
def test_a33_a_refused_latest_snapshot_keeps_the_last_accepted_answer_and_says_so(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0))])), (h.at(9), d3.bad())])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_REPORTED" and '"on"' in ans.short.text
    assert "NOTE_REFUSED" in tids(ans)


def test_a34_only_refused_snapshots_is_unknown_never_off(tmp_path):
    s = build(tmp_path, [(h.at(5), d3.bad()), (h.at(7), d3.bad())])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_UNKNOWN"


def test_a35_refused_snapshots_before_the_first_accepted_one_are_noted_in_the_room_answer(tmp_path):
    s = build(tmp_path, [(h.at(2), d3.bad()), (h.at(3), d3.bad()), (h.at(4), d3.bad()),
                         (h.at(5), snap([st(LAMP_E, "on", h.at(0))]))])
    ch = room(s, "bedroom", h.at(0), h.at(10))
    assert "HH_ROOM_REFUSED" in tids(ch)


def test_a36_a_command_inside_a_refused_snapshot_is_never_recorded(tmp_path):
    bad = json.loads(cmd_snap([], "z", LAMP_E, h.at(1)))
    bad["format"] = "not-a-snapshot"
    s = build(tmp_path, [(h.at(5), json.dumps(bad).encode()), (h.at(9), snap([st(LAMP_E, "on", h.at(7))]))])
    assert tr.followups(s, now=h.at(10)) == ()
    ch = room(s, "bedroom", h.at(0), h.at(10))
    assert "HH_ROOM_COMMAND" not in tids(ch)


def test_a37_a_change_hidden_behind_a_refused_snapshot_is_not_reported_as_no_change(tmp_path):
    """off, refused, off again: something may have happened in between, so a quiet window is 'not known'."""
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "off", h.at(0))])), (h.at(9), d3.bad()),
                         (h.at(12), snap([st(LAMP_E, "off", h.at(11))]))])
    ch = room(s, "bedroom", h.at(6), h.at(15))
    assert ch.short.template == "HH_ROOM_UNSURE"
    assert "HH_ROOM_REFUSED" in tids(ch)


# =========================================================================================
# 7. Assumed states masquerading as observations
# =========================================================================================
def test_a38_a_hub_assumption_alone_is_never_reported_on(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_C, "on", h.at(0), assumed=True)]))])
    ans = is_on(s, "lamp_c")
    assert ans.short.template == "HH_SHORT_ASSUMED"
    assert tr.power_basis(s, "lamp_c", now=h.at(10)).verdict == "ASSUMED_ONLY"


def test_a39_a_newer_hub_assumption_does_not_override_a_measured_report(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_C, "off", h.at(0))])),
                         (h.at(9), snap([st(LAMP_C, "on", h.at(7), assumed=True)]))])
    ans = is_on(s, "lamp_c")
    assert ans.short.template == "HH_SHORT_CONFLICT_ASSUMED"
    assert [x.kind for x in ans.lines if x.template == "HH_SIDE_ASSUMED"] == ["ESTIMATED"]


def test_a40_an_older_measured_report_arriving_after_an_assumption_does_not_become_the_answer(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_C, "on", h.at(3), assumed=True)])),
                         (h.at(9), snap([st(LAMP_C, "off", h.at(1))]))])
    ans = is_on(s, "lamp_c")
    assert ans.short.template == "HH_SHORT_CONFLICT_ASSUMED"


def test_a41_an_assumption_resent_unchanged_past_its_ttl_is_a_stale_assumption_not_an_old_observation(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_C, "on", h.at(0), assumed=True)])),
                         (h.at(305), snap([st(LAMP_C, "on", h.at(0), assumed=True)]))])
    ans = is_on(s, "lamp_c", now=h.at(310))
    assert ans.short.template == "HH_SHORT_STALE_ASSUMED"


def test_a42_measured_and_assumed_copies_of_one_entity_in_one_snapshot_are_dropped_not_merged(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_C, "on", h.at(0)), st(LAMP_C, "on", h.at(0), assumed=True)]))])
    ans = is_on(s, "lamp_c")
    assert ans.short.template == "HH_SHORT_UNKNOWN"


# =========================================================================================
# 8. A command is never an outcome
# =========================================================================================
def test_a43_a_command_with_nothing_after_it_is_unverified(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([st(LAMP_C, "off", h.at(0))], "a", LAMP_C, h.at(1)))])
    f = followup(s, LAMP_C, h.at(10))
    assert f.evidence == "NONE_AFTER" and f.items == ()
    ans = is_on(s, "lamp_c")
    assert '"off"' in ans.short.text


def test_a44_a_command_followed_only_by_the_hub_assumption_is_derived_only(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([], "a", LAMP_C, h.at(1))),
                         (h.at(8), snap([st(LAMP_C, "on", h.at(6), assumed=True)]))])
    f = followup(s, LAMP_C, h.at(10))
    assert f.evidence == "DERIVED_ONLY" and [i.relation for i in f.items] == ["HUB_ASSUMPTION"]
    assert is_on(s, "lamp_c").short.template == "HH_SHORT_ASSUMED"


def test_a45_a_command_to_the_plug_followed_by_the_plugs_own_report_is_same_device_not_separate(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([], "a", PLUG_LOAD, h.at(1))), (h.at(9), snap([st(PLUG_LOAD, "on", h.at(7))]))])
    f = followup(s, PLUG_LOAD, h.at(10))
    assert f.evidence == "DERIVED_ONLY" and [i.relation for i in f.items] == ["SAME_DEVICE"]


def test_a46_a_separate_report_observed_before_the_command_but_received_after_is_not_a_follow_up(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([st(LAMP_E, "off", h.at(0))], "a", LAMP_E, h.at(3))),
                         (h.at(9), snap([st(SWITCH_F, "on", h.at(2))]))])
    f = followup(s, LAMP_E, h.at(10))
    assert f.evidence == "NONE_AFTER" and f.items == ()


def test_a47_a_separate_report_observed_exactly_at_the_command_time_is_not_after_it(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([], "a", LAMP_E, h.at(7))), (h.at(9), snap([st(SWITCH_F, "on", h.at(7))]))])
    f = followup(s, LAMP_E, h.at(10))
    assert f.evidence == "NONE_AFTER"


def test_a48_a_command_dated_in_the_future_gets_no_follow_up_from_earlier_reports(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([st(LAMP_E, "off", h.at(0))], "a", LAMP_E, h.at(500))),
                         (h.at(9), snap([st(SWITCH_F, "on", h.at(7))]))])
    f = followup(s, LAMP_E, h.at(10))
    assert f.evidence == "NONE_AFTER"


def test_a49_a_tv_command_followed_by_playing_and_a_separate_plug_report_off_stays_unverified(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([st(PLUG_LOAD, "off", h.at(0))], "a", TV_MEDIA, h.at(1))),
                         (h.at(8), snap([st(TV_MEDIA, "playing", h.at(6)), st(PLUG_LOAD, "off", h.at(6))]))])
    f = followup(s, TV_MEDIA, h.at(10))
    rel = {i.source_id: i.relation for i in f.items}
    assert rel["sim.media_player.tv_a"] == "MEDIA_SESSION"
    assert rel["sim.binary_sensor.plug_b_load"] == "SEPARATE_DEVICE"
    assert f.evidence == "SEPARATE_DEVICE_AFTER" and f.outcome == "UNVERIFIED"
    assert is_on(s).short.template == "HH_SHORT_CONFLICT"


def test_a50_a_tv_command_then_a_refused_snapshot_then_playing_only_is_derived_only(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([], "a", TV_MEDIA, h.at(1))), (h.at(9), d3.bad()),
                         (h.at(12), snap([st(TV_MEDIA, "playing", h.at(11))]))])
    f = followup(s, TV_MEDIA, h.at(15))
    assert f.evidence == "DERIVED_ONLY" and [i.relation for i in f.items] == ["MEDIA_SESSION"]
    assert tr.power_basis(s, "tv_a", now=h.at(15)).verdict == "NOT_CURRENT"


def test_a51_a_command_repeated_across_snapshots_is_one_unverified_follow_up(tmp_path):
    s = build(tmp_path, [(h.at(5), cmd_snap([], "a", LAMP_E, h.at(1))),
                         (h.at(8), d3.snap([st(LAMP_E, "on", h.at(6))], "b", events=[d3.cmd(LAMP_E, h.at(1))]))])
    f = followup(s, LAMP_E, h.at(10))
    assert f.evidence == "DERIVED_ONLY"


# =========================================================================================
# 9. Unreadable values are never on or off
# =========================================================================================
@pytest.mark.parametrize("value", ["ON", "On", 1, "true"], ids=["upper", "capital", "one", "true"])
def test_a52_a_power_value_in_an_unexpected_form_is_unreadable_never_on(tmp_path, value):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, value, h.at(0))]))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_UNKNOWN"


def test_a53_a_lamp_that_reports_on_then_unavailable_is_unknown_never_still_on(tmp_path):
    s = build(tmp_path, [(h.at(5), snap([st(LAMP_E, "on", h.at(0))])), (h.at(9), snap([st(LAMP_E, "unavailable", h.at(8))]))])
    ans = is_on(s, "lamp_e")
    assert ans.short.template == "HH_SHORT_UNKNOWN"
    ch = room(s, "bedroom", h.at(0), h.at(10))
    assert "HH_CHG_INVALID" in tids(ch)
