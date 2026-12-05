"""DI-3 (offline observation tracking): what came after a recorded command (spec 4.2; plan T3-10..20).  Written before the code.
A command is never an outcome: every follow-up is UNVERIFIED, whatever arrived afterwards."""
from __future__ import annotations

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import tracking as tr


def _one(sc, now):
    fus = tr.followups(sc, now=now)
    assert len(fus) == 1
    lines = tr.followup_lines(sc, now=now)
    oracle.lines_ok(lines)
    assert "Outcome unverified" in lines[-1].text
    assert fus[0].outcome == "UNVERIFIED"
    return fus[0], lines


def _rel(fu):
    return sorted((it.entity_id, it.relation) for it in fu.items)


def test_t3_10_nothing_after(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0)), "s0")
    s1 = d.snap([], "s1", events=[d.cmd(d.LAMP_C, h.at(12))])
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(15), s1)])
    fu, lines = _one(sc, h.at(20))
    assert fu.evidence == "NONE_AFTER" and fu.items == ()
    assert [x.template for x in lines] == ["TR_CMD", "TR_FU_NONE"]


def test_t3_11_hub_assumption_after_is_derived(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), lamp_c="off"), "s0", events=[d.cmd(d.LAMP_C, h.at(2))])
    s1 = d.snap([h.st(d.LAMP_C, "on", h.at(8), assumed=True)], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu, lines = _one(sc, h.at(12))
    assert fu.evidence == "DERIVED_ONLY"
    assert [(it.relation, it.basis) for it in fu.items] == [("HUB_ASSUMPTION", "ASSUMED")]
    item = next(x for x in lines if x.template == "TR_ITEM_ASSUMED")
    assert item.kind == "ESTIMATED" and "the hub assumed" in item.text
    assert not any(x.kind == "OBSERVED" for x in lines)


def test_t3_12_same_entity_report_is_same_device(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), lamp_c="off"), "s0", events=[d.cmd(d.LAMP_C, h.at(2))])
    s1 = d.snap([h.st(d.LAMP_C, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu, lines = _one(sc, h.at(12))
    assert fu.evidence == "DERIVED_ONLY" and _rel(fu) == [(d.LAMP_C, "SAME_DEVICE")]
    assert "TR_ITEM_SAME" in [x.template for x in lines]
    assert not any("separate device (" in x.text for x in lines)


def test_t3_13_acceptance_cast_playing_after_a_tv_command_is_not_separate_proof(tmp_path):
    """TCL Google TV style: the Cast session and the TV's own power sensor are one registry device."""
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load=None), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap([h.st(d.TV_MEDIA, "playing", h.at(8)), h.st(d.TV_POWER, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu, lines = _one(sc, h.at(12))
    assert fu.device_id == "dev_tv_a"
    assert _rel(fu) == [(d.TV_POWER, "SAME_DEVICE"), (d.TV_MEDIA, "MEDIA_SESSION")]
    assert fu.evidence == "DERIVED_ONLY"
    tids = [x.template for x in lines]
    assert "TR_ITEM_MEDIA" in tids and "TR_ITEM_SEPARATE" not in tids and tids[-1] == "TR_FU_DERIVED"


def test_t3_14_separate_device_after_is_still_unverified(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load="off"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap([h.st(d.PLUG_LOAD, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu, lines = _one(sc, h.at(12))
    assert fu.evidence == "SEPARATE_DEVICE_AFTER" and _rel(fu) == [(d.PLUG_LOAD, "SEPARATE_DEVICE")]
    assert lines[-1].template == "TR_FU_SEPARATE" and "not a verified physical outcome" in lines[-1].text
    sep = next(x for x in lines if x.template == "TR_ITEM_SEPARATE")
    assert '"Plug B"' in sep.text


def test_t3_15_back_dated_command_cannot_claim_an_earlier_snapshot(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(5)), "s0")
    s1 = d.snap([], "s1", events=[d.cmd(d.LAMP_C, h.at(0))])
    sc = h.scene(tmp_path, [(h.at(6), s0), (h.at(15), s1)])
    fu, _ = _one(sc, h.at(20))
    assert fu.evidence == "NONE_AFTER" and fu.items == ()


def test_t3_16_unreadable_command_time(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0)), "s0", events=[d.cmd(d.LAMP_C, "not-a-time")])
    s1 = d.snap([h.st(d.LAMP_C, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu, lines = _one(sc, h.at(12))
    assert (fu.evidence, fu.at, fu.items) == ("TIME_UNKNOWN", None, ())
    assert [x.template for x in lines] == ["TR_CMD_NO_TIME", "TR_FU_TIME_UNKNOWN"]


def test_t3_17_untracked_target(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0)), "s0", events=[d.cmd("light.not_routed", h.at(2))])
    sc = h.scene(tmp_path, [(h.at(5), s0)])
    fu, lines = _one(sc, h.at(8))
    assert fu.evidence == "NOT_TRACKED" and fu.resources == ()
    assert lines[-1].template == "TR_FU_NOT_TRACKED"


def test_t3_18_report_before_the_command_in_the_same_snapshot(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(1)), "s0", events=[d.cmd(d.LAMP_C, h.at(3))])
    sc = h.scene(tmp_path, [(h.at(5), s0)])
    fu, _ = _one(sc, h.at(8))
    assert fu.evidence == "NONE_AFTER"


def test_t3_19_repeated_command_is_one_followup(tmp_path):
    ev = [d.cmd(d.LAMP_C, h.at(2))]
    s0 = d.snap(h.fresh_all(h.at(0)), "s0", events=ev)
    s1 = d.snap([h.st(d.LAMP_C, "on", h.at(8))], "s1", events=ev)
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu, _ = _one(sc, h.at(12))
    assert fu.first_step == 0 and _rel(fu) == [(d.LAMP_C, "SAME_DEVICE")]


def test_t3_20_commanded_entity_quarantined_gives_device_unknown(tmp_path):
    orphan = [{"entity_id": e, "device_id": ("dev_missing" if e == d.LAMP_C else dv), "platform": "x"}
              for e, dv in h.ENTITY_DEVICE.items()]
    s0 = d.snap(h.fresh_all(h.at(0)), "s0", events=[d.cmd(d.LAMP_C, h.at(2))], entities=orphan)
    s1 = d.snap([h.st(d.LAMP_C, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu, lines = _one(sc, h.at(12))
    assert fu.device_id is None and fu.evidence == "DERIVED_ONLY"
    assert fu.items and all(it.relation == "DEVICE_UNKNOWN" for it in fu.items)
    assert "TR_ITEM_DEVICE_UNKNOWN" in [x.template for x in lines]
