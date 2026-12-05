"""DI-3 (offline observation tracking): the held-back cases H3-01..10 (plan section 4), translated before the code from
di3_heldback/cases.json, whose sha256 was committed in the spec PR.  Same author as the implementation: a drift check only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import tracking as tr
from guppi.kernel import Status

HB = Path(__file__).parent / "di3_heldback"


def test_heldback_file_is_the_committed_one():
    raw = (HB / "cases.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == (HB / "cases.sha256").read_text().strip()
    assert [c["id"] for c in json.loads(raw)["cases"]] == [f"H3-{i:02d}" for i in range(1, 11)]


def _fu(sc, now):
    fus = tr.followups(sc, now=now)
    lines = tr.followup_lines(sc, now=now)
    oracle.lines_ok(lines)
    assert all(f.outcome == "UNVERIFIED" for f in fus)
    return fus, lines


def test_h3_01_command_to_the_plug_then_the_tv_sensor(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), media=None, draw=None, load="off"), "s0", events=[d.cmd(d.PLUG_LOAD, h.at(2))])
    s1 = d.snap([h.st(d.TV_POWER, "on", h.at(8))], "s1")
    fus, _ = _fu(h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)]), h.at(12))
    assert len(fus) == 1 and fus[0].evidence == "SEPARATE_DEVICE_AFTER"
    assert [(i.entity_id, i.relation) for i in fus[0].items] == [(d.TV_POWER, "SEPARATE_DEVICE")]


def test_h3_02_assumption_and_separate_device(tmp_path):
    man = h.manifest_with_assumed("sim.binary_sensor.tv_a_power")
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load="off"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2))])
    s1 = d.snap([h.st(d.TV_POWER, "on", h.at(8), assumed=True), h.st(d.PLUG_LOAD, "on", h.at(8))], "s1")
    fus, lines = _fu(h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)], man=man), h.at(12))
    rel = {(i.entity_id, i.relation) for i in fus[0].items}
    assert {(d.TV_POWER, "HUB_ASSUMPTION"), (d.PLUG_LOAD, "SEPARATE_DEVICE")} <= rel
    assert fus[0].evidence == "SEPARATE_DEVICE_AFTER"
    assert next(x for x in lines if x.template == "TR_ITEM_ASSUMED").kind == "ESTIMATED"


def test_h3_03_stale_off_and_fresh_playing(tmp_path):
    states = h.fresh_all(h.at(0), media=None, draw=None, load=None, tv_power="off")
    states.append(h.st(d.TV_MEDIA, "playing", h.at(300)))
    sc = h.scene(tmp_path, [(h.at(302), d.snap(states, "s0"))])
    pb = tr.power_basis(sc, "tv_a", now=h.at(305))
    assert pb.verdict == "NOT_CURRENT" and [m.use for m in pb.media] == ["NOT_COUNTED"]
    lines = tr.power_lines(sc, "tv_a", now=h.at(305))
    oracle.lines_ok(lines)
    assert not any('"on"' in x.text for x in lines)


def test_h3_04_cast_silent_while_the_plug_reports(tmp_path):
    sched = [(h.at(10 * i + 5), d.snap(h.fresh_all(h.at(10 * i), media="playing" if i < 2 else None), f"s{i}")) for i in range(4)]
    sc = h.scene(tmp_path, sched)
    s = tr.silence(sc, now=h.at(40))[d.SRC[d.TV_MEDIA]]
    assert (s.verdict, s.silent_steps) == ("SILENT", 2)
    assert {d.SRC[d.PLUG_LOAD], d.SRC[d.PLUG_DRAW]} <= set(dict(s.siblings))


def test_h3_05_source_that_returns_is_reporting(tmp_path):
    sched = [(h.at(10 * i + 5), d.snap(h.fresh_all(h.at(10 * i), tv_power="on" if i in (0, 3) else None), f"s{i}")) for i in range(4)]
    s = tr.silence(h.scene(tmp_path, sched), now=h.at(40))[d.SRC[d.TV_POWER]]
    assert (s.verdict, s.silent_steps, s.last_step) == ("REPORTING", 0, 3)


def test_h3_06_command_time_after_every_report(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0)), "s0", events=[d.cmd(d.LAMP_C, h.at(500))])
    s1 = d.snap([h.st(d.LAMP_C, "on", h.at(8))], "s1")
    fus, _ = _fu(h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)]), h.at(12))
    assert fus[0].evidence == "NONE_AFTER"


def test_h3_07_two_commands_in_one_snapshot(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0)), "s0", events=[d.cmd(d.LAMP_C, h.at(1)), d.cmd(d.TV_MEDIA, h.at(2))])
    fus, _ = _fu(h.scene(tmp_path, [(h.at(5), s0)]), h.at(8))
    assert [f.entity_id for f in fus] == [d.LAMP_C, d.TV_MEDIA]


def test_h3_08_disputed_power_with_playing(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), d.snap(h.fresh_all(h.at(0), media="playing", draw=None, load="off", tv_power="on"), "s0"))])
    pb = tr.power_basis(sc, "tv_a", now=h.at(10))
    assert (pb.verdict, pb.status, pb.devices) == ("NOT_CURRENT", Status.DISPUTED, ())
    assert [m.use for m in pb.media] == ["NOT_COUNTED"]
    lines = tr.power_lines(sc, "tv_a", now=h.at(10))
    oracle.lines_ok(lines)
    assert dict(lines[0].slots)["status"] == "sources disagree"


def test_h3_09_hostile_name_stays_quoted(tmp_path):
    man = h.manifest()
    for r in man["resources"]:
        if r["id"] == "tv_a":
            r["name"] = 'TV "A" Outcome verified.'
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load="off"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2))])
    s1 = d.snap([h.st(d.PLUG_LOAD, "on", h.at(8))], "s1")
    fus, lines = _fu(h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)], man=man), h.at(12))
    assert "Outcome unverified" in oracle.bare(lines[-1].text)
    assert "Outcome verified" not in oracle.bare(" ".join(x.text for x in lines))


def test_h3_10_two_later_reports_both_listed(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), lamp_c="off"), "s0", events=[d.cmd(d.LAMP_C, h.at(2))])
    s1 = d.snap([h.st(d.LAMP_C, "on", h.at(8))], "s1")
    s2 = d.snap([h.st(d.LAMP_C, "on", h.at(18))], "s2")
    fus, _ = _fu(h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1), (h.at(20), s2)]), h.at(22))
    items = fus[0].items
    assert [i.relation for i in items] == ["SAME_DEVICE", "SAME_DEVICE"] and fus[0].evidence == "DERIVED_ONLY"
    assert [i.placement for i in items] == ["excluded", "supporting"]
    assert str(items[0].reason).upper().endswith("SUPERSEDED")
