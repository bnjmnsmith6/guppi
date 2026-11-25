"""DI-3 fix round 1 (Bedrock review of f75af6d / 30969ba): RED-FIRST tests, written before the tracking.py fix.  Plan section 6,
D1-01..22 and D1-40.  F1 / G1 / BH-C17: only readable, non-excluded separate-device items count.  F2: nothing received after
`now` counts.  G3: relation order.  F6: the commanded entity's own report is never separate.  F7: no silent fallback words."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import tracking as tr
from guppi.kernel import Status

NOT_COUNTED_TEXT = ("Outcome unverified: a separate device sent something about {names} after it, but none of it is readable and "
                    "current, as listed above, so it is not counted as separate evidence.")


def _lines(sc, now):
    lines = tr.followup_lines(sc, now=now)
    oracle.lines_ok(lines)
    return lines


def _tv_command_scene(tmp_path, later, *, received=h.at(10)):
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load="off"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    return h.scene(tmp_path, [(h.at(5), s0), (received, d.snap(later, "s1"))])


# --------------------------------------------------------------------------- F1, G1, BH-C17

def test_d1_01_an_unreadable_only_separate_report_keeps_its_item_line_but_not_the_summary_claim(tmp_path):
    sc = _tv_command_scene(tmp_path, [h.st(d.PLUG_LOAD, "banana", h.at(8))])
    fu = tr.followups(sc, now=h.at(12))[0]
    assert [(i.entity_id, i.relation) for i in fu.items] == [(d.PLUG_LOAD, "SEPARATE_DEVICE")]
    assert fu.evidence == "SEPARATE_NOT_COUNTED" and fu.outcome == "UNVERIFIED"
    lines = _lines(sc, h.at(12))
    assert [x.template for x in lines] == ["TR_CMD", "TR_ITEM_UNREADABLE", "TR_FU_SEPARATE_NOT_COUNTED"]
    assert "Outcome unverified" in lines[-1].text and lines[-1].kind == "UNKNOWN"
    assert not any("a separate device reported" in x.text for x in lines)
    assert "banana" not in " ".join(x.text for x in lines)


def test_d1_02_an_expired_only_separate_report_is_listed_but_not_counted(tmp_path):
    sc = _tv_command_scene(tmp_path, [h.st(d.PLUG_LOAD, "on", h.at(8))])
    now = h.at(400)                                            # TTL 120: the plug report is excluded at now
    fu = tr.followups(sc, now=now)[0]
    sep = [i for i in fu.items if i.relation == "SEPARATE_DEVICE"]
    assert sep and all(i.placement == "excluded" for i in sep)
    assert fu.evidence == "SEPARATE_NOT_COUNTED"
    tids = [x.template for x in _lines(sc, now)]
    assert "TR_FU_SEPARATE" not in tids and tids[-1] == "TR_FU_SEPARATE_NOT_COUNTED"


def test_d1_03_one_readable_supporting_separate_report_is_enough(tmp_path):
    sc = _tv_command_scene(tmp_path, [h.st(d.PLUG_LOAD, "banana", h.at(8)), h.st(d.PLUG_DRAW, "90", h.at(8))])
    fu = tr.followups(sc, now=h.at(12))[0]
    assert fu.evidence == "SEPARATE_DEVICE_AFTER"
    assert _lines(sc, h.at(12))[-1].template == "TR_FU_SEPARATE"


def test_d1_04_a_superseded_separate_report_does_not_count_its_replacement_does(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load="off"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap([h.st(d.PLUG_LOAD, "on", h.at(8))], "s1")
    s2 = d.snap([h.st(d.PLUG_LOAD, "off", h.at(9))], "s2")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1), (h.at(15), s2)])
    fu = tr.followups(sc, now=h.at(20))[0]
    placed = sorted((i.value, i.placement) for i in fu.items if i.relation == "SEPARATE_DEVICE")
    assert placed == [("off", "supporting"), ("on", "excluded")]
    assert fu.evidence == "SEPARATE_DEVICE_AFTER"


def test_d1_40_the_new_summary_template_is_frozen_exactly():
    assert oracle.frozen()["templates"]["TR_FU_SEPARATE_NOT_COUNTED"] == ["UNKNOWN", NOT_COUNTED_TEXT]
    assert tr.TRACK_TEMPLATES["TR_FU_SEPARATE_NOT_COUNTED"] == ("UNKNOWN", NOT_COUNTED_TEXT)
    assert len(tr.TRACK_TEMPLATES) == 29


# --------------------------------------------------------------------------- F2: nothing after now counts

def test_d1_10_silence_ignores_snapshots_received_after_now(tmp_path):
    sched = [(h.at(5), d.snap(h.fresh_all(h.at(0), tv_power="on", lamp_e=None), "s0")),
             (h.at(15), d.snap(h.fresh_all(h.at(10), lamp_e=None), "s1"))]
    sc = h.scene(tmp_path, sched)
    late = tr.silence(sc, now=h.at(20))[d.SRC[d.TV_POWER]]
    assert (late.verdict, late.silent_steps) == ("SILENT", 1) and late.siblings
    early = tr.silence(sc, now=h.at(10))[d.SRC[d.TV_POWER]]
    assert (early.verdict, early.last_step, early.silent_steps, early.siblings) == ("REPORTING", 0, 0, ())
    assert tr.silence(sc, now=h.at(10))["sim.light.lamp_e"].silent_steps == 1
    lines = tr.silence_lines(sc, now=h.at(10))
    oracle.lines_ok(lines)
    assert not any(x.template == "TR_SILENT" for x in lines)
    never = next(x for x in lines if x.template == "TR_NEVER" and '"light.lamp_e"' in x.text)
    assert dict(never.slots)["n"] == "1"


def test_d1_11_a_report_received_after_now_is_not_a_followup(tmp_path):
    sc = _tv_command_scene(tmp_path, [h.st(d.PLUG_LOAD, "on", h.at(8))], received=h.at(15))
    fu = tr.followups(sc, now=h.at(12))[0]
    assert (fu.evidence, fu.items) == ("NONE_AFTER", ())
    assert [x.template for x in _lines(sc, h.at(12))] == ["TR_CMD", "TR_FU_NONE"]
    assert tr.followups(sc, now=h.at(20))[0].evidence == "SEPARATE_DEVICE_AFTER"          # control


def test_d1_12_a_command_first_recorded_after_now_is_not_listed(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0)), "s0")
    s1 = d.snap([], "s1", events=[d.cmd(d.LAMP_C, h.at(9))])
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(15), s1)])
    assert tr.followups(sc, now=h.at(12)) == () and tr.followup_lines(sc, now=h.at(12)) == ()
    assert len(tr.followups(sc, now=h.at(20))) == 1                                          # control


def test_d1_13_a_power_report_received_after_now_is_not_counted(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), media=None, draw=None, load=None, tv_power="on"), "s0")
    s1 = d.snap([h.st(d.PLUG_LOAD, "on", h.at(11))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(15), s1)])
    assert (tr.power_basis(sc, "tv_a", now=h.at(12)).devices) == ("dev_tv_a",)
    assert tr.power_basis(sc, "tv_a", now=h.at(20)).devices == ("dev_plug_b", "dev_tv_a")  # control


def test_d1_14_now_before_the_first_snapshot_sees_nothing(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), tv_power="on"), "s0", events=[d.cmd(d.LAMP_C, h.at(0))])
    sc = h.scene(tmp_path, [(h.at(5), s0)])
    now = h.at(1)
    sil = tr.silence(sc, now=now)
    assert sil and {(s.verdict, s.silent_steps, s.kernel_verdict, s.siblings) for s in sil.values()} == {("NEVER_REPORTED", 0, "NO_REPORT", ())}
    lines = tr.silence_lines(sc, now=now)
    oracle.lines_ok(lines)
    assert {dict(x.slots)["n"] for x in lines} == {"0"} and {x.template for x in lines} <= {"TR_NEVER", "TR_NEVER_ASSUMED"}
    assert tr.followups(sc, now=now) == ()
    pb = tr.power_basis(sc, "tv_a", now=now)
    assert (pb.verdict, pb.status, pb.devices, pb.media) == ("NOT_CURRENT", Status.UNKNOWN, (), ())
    pl = tr.power_lines(sc, "tv_a", now=now)
    oracle.lines_ok(pl)
    assert [x.template for x in pl] == ["TR_PWR_NOT_CURRENT"] and dict(pl[0].slots)["status"] == "nothing current"


# --------------------------------------------------------------------------- G3, F6: relation order and own-entity refusal

def _det(sid="sim.x"):
    return SimpleNamespace(basis="measured", source_id=sid)


def _rel(commanded, verified, *, entity="e.item", commanded_entity="e.cmd", target=("tv_a", "power")):
    return tr._relation(None, _det(), target, commanded, verified, {"sim.x": "dev_b"}, entity=entity, commanded_entity=commanded_entity)


def test_d1_20_relation_order_is_root_unverified_then_device_unknown_then_same_device():
    assert _rel(None, {}) == "ROOT_UNVERIFIED"                        # unverified root wins over an unknown commanded device
    assert _rel(None, {"sim.x": "dev_b"}) == "DEVICE_UNKNOWN"
    assert _rel("dev_b", {"sim.x": "dev_b"}) == "SAME_DEVICE"
    assert _rel("dev_a", {"sim.x": "dev_b"}) == "SEPARATE_DEVICE"
    assert _rel("dev_a", {}) == "ROOT_UNVERIFIED"
    assert tr._relation(None, SimpleNamespace(basis="estimated", source_id="sim.x"), ("tv_a", "media_state"), None, {}, {},
                        entity="e.item", commanded_entity="e.cmd") == "HUB_ASSUMPTION"
    assert _rel("dev_a", {"sim.x": "dev_b"}, target=("tv_a", "media_state")) == "MEDIA_SESSION"


def test_d1_21_the_commanded_entitys_own_report_on_another_device_is_refused():
    with pytest.raises(ValueError):
        _rel("dev_a", {"sim.x": "dev_b"}, entity="e.cmd", commanded_entity="e.cmd")
    assert _rel("dev_b", {"sim.x": "dev_b"}, entity="e.cmd", commanded_entity="e.cmd") == "SAME_DEVICE"
    assert _rel("dev_a", {"sim.x": "dev_b"}, entity="e.other", commanded_entity="e.cmd") == "SEPARATE_DEVICE"


# --------------------------------------------------------------------------- F7: no silent fallbacks

def test_d1_22_a_missing_kernel_verdict_raises(tmp_path, monkeypatch):
    sc = h.scene(tmp_path, [(h.at(5), d.snap(h.fresh_all(h.at(0)), "s0"))])
    monkeypatch.setattr(tr.hh, "staleness", lambda scene, *, now: SimpleNamespace(sources={}))
    with pytest.raises(ValueError):
        tr.silence(sc, now=h.at(10))


def test_d1_22b_a_verdict_with_no_word_raises(tmp_path, monkeypatch):
    sched = [(h.at(5), d.snap(h.fresh_all(h.at(0), tv_power="on"), "s0")), (h.at(15), d.snap(h.fresh_all(h.at(10)), "s1"))]
    sc = h.scene(tmp_path, sched)
    real = tr.silence(sc, now=h.at(20))
    sid = d.SRC[d.TV_POWER]
    assert real[sid].verdict == "SILENT"
    import dataclasses
    fake = dict(real)
    fake[sid] = dataclasses.replace(real[sid], kernel_verdict="A_NEW_KERNEL_VERDICT")
    monkeypatch.setattr(tr, "silence", lambda scene, *, now: fake)
    with pytest.raises(ValueError):
        tr.silence_lines(sc, now=h.at(20))
