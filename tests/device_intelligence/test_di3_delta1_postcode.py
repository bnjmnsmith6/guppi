"""DI-3 fix round 1 (Bedrock review of 30969ba): POST-CODE tests for the mutation-run-2 survivors Bedrock showed are real gaps
(O158, O225) and the fixture gaps (O066, O076, O207).  Plan D1-30..34.  They pin behavior the spec already requires and pass on
30969ba's tracking.py; they are not independent of the code."""
from __future__ import annotations

import json

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import tracking as tr
from guppi.awareness.explain import _value


def test_d1_30_a_followup_item_on_power_draw_renders_its_property_word(tmp_path):
    """O158: the property word is looked up by the item's property, never by its resource."""
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw="5", load="off"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap([h.st(d.PLUG_DRAW, "90", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu = tr.followups(sc, now=h.at(12))[0]
    assert [(i.target, i.entity_id) for i in fu.items] == [(("tv_a", "draw_w"), d.PLUG_DRAW)]
    lines = tr.followup_lines(sc, now=h.at(12))
    oracle.lines_ok(lines)
    item = next(x for x in lines if x.subject == ("tv_a", "draw_w"))
    assert dict(item.slots)["prop"] == "power draw" and item.text.startswith('"TV A" power draw: ')


def test_d1_31_media_value_text_in_power_lines(tmp_path):
    """O225: a typed media value renders as its value, never as "unreadable", in both media lines."""
    sc = h.scene(tmp_path, [(h.at(5), d.snap(h.fresh_all(h.at(0), media="playing", draw=None, load=None), "s0"))])
    lines = tr.power_lines(sc, "tv_a", now=h.at(10))
    oracle.lines_ok(lines)
    media = next(x for x in lines if x.template == "TR_PWR_MEDIA")
    assert dict(media.slots)["value"] == _value("playing") and "unreadable" not in media.text
    sc2 = h.scene(tmp_path / "b", [(h.at(5), d.snap(h.fresh_all(h.at(0), media="paused", draw=None, load=None, tv_power="on"), "s0"))])
    lines2 = tr.power_lines(sc2, "tv_a", now=h.at(10))
    oracle.lines_ok(lines2)
    same = next(x for x in lines2 if x.template == "TR_PWR_MEDIA_SAME")
    assert dict(same.slots)["value"] == _value("paused") and "unreadable" not in same.text


def test_d1_32_a_measured_route_has_measured_basis(tmp_path):
    """O066: the structured basis of a measured route."""
    sc = h.scene(tmp_path, [(h.at(5), d.snap(h.fresh_all(h.at(0)), "s0"))])
    sil = tr.silence(sc, now=h.at(10))
    assert sil[d.SRC[d.PLUG_LOAD]].basis == "MEASURED" and sil[d.SRC[d.LAMP_C] + "#assumed"].basis == "ASSUMED"


def test_d1_33_never_reported_counts_accepted_snapshots_only(tmp_path):
    """O076: 2 accepted and 1 refused snapshot; TR_NEVER says 2."""
    sched = [(h.at(5), d.snap(h.fresh_all(h.at(0), lamp_e=None), "s0")), (h.at(15), d.bad()),
             (h.at(25), d.snap(h.fresh_all(h.at(20), lamp_e=None), "s2"))]
    sc = h.scene(tmp_path, sched)
    lines = tr.silence_lines(sc, now=h.at(30))
    oracle.lines_ok(lines)
    never = next(x for x in lines if x.template == "TR_NEVER" and '"light.lamp_e"' in x.text)
    assert dict(never.slots)["n"] == "2"
    assert tr.silence(sc, now=h.at(30))["sim.light.lamp_e"].silent_steps == 2


def manifest_with_media_dispute() -> dict:
    """Test-local (the shipped fixture is unchanged): Speaker D's media session is routed to TV A, so TV A has two media sources."""
    m = h.manifest()
    src = next(s for s in m["sources"] if s["source_id"] == "sim.media_player.spk_d")
    src["target"] = dict(src["target"], resource="tv_a")
    return json.loads(json.dumps(m))


def test_d1_34_conflicting_media_sessions_are_listed_and_not_counted(tmp_path):
    """O207: a media dispute; both conflicting sessions are listed as NOT_COUNTED, and neither is a device."""
    states = h.fresh_all(h.at(0), media="playing", spk="idle", draw=None, load="on", tv_power="on")
    sc = h.scene(tmp_path, [(h.at(5), d.snap(states, "s0"))], man=manifest_with_media_dispute())
    pb = tr.power_basis(sc, "tv_a", now=h.at(10))
    assert pb.devices == ("dev_plug_b", "dev_tv_a")
    assert sorted((m.entity_id, m.value, m.use) for m in pb.media) == [("media_player.spk_d", "idle", "NOT_COUNTED"),
                                                                        (d.TV_MEDIA, "playing", "NOT_COUNTED")]
    lines = tr.power_lines(sc, "tv_a", now=h.at(10))
    oracle.lines_ok(lines)
    assert sorted(x.template for x in lines if x.template.startswith("TR_PWR_MEDIA")) == ["TR_PWR_MEDIA", "TR_PWR_MEDIA_SAME"]


# --------------------------------------------------------------------------- after mutation run 3 (0a57359), post-code

def test_d1_35_a_snapshot_received_exactly_at_now_counts(tmp_path):
    """Run-3 O042 (`received_at <= now` -> `<`): principle 7 is "at or before now"."""
    s0 = d.snap(h.fresh_all(h.at(0), media=None, draw=None, load=None, tv_power="on"), "s0", events=[d.cmd(d.LAMP_C, h.at(1))])
    sc = h.scene(tmp_path, [(h.at(5), s0)])
    assert tr.silence(sc, now=h.at(5))[d.SRC[d.TV_POWER]].verdict == "REPORTING"
    assert len(tr.followups(sc, now=h.at(5))) == 1
    assert tr.power_basis(sc, "tv_a", now=h.at(5)).devices == ("dev_tv_a",)


def test_d1_36_an_uncounted_separate_report_beside_derived_ones_is_still_named(tmp_path):
    """Run-3 O158 (`any` -> `all` for SEPARATE_NOT_COUNTED): an unreadable plug report next to the TV's own power report."""
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load="off", tv_power="off"), "s0",
                events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap([h.st(d.PLUG_LOAD, "banana", h.at(8)), h.st(d.TV_POWER, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu = tr.followups(sc, now=h.at(12))[0]
    assert sorted((i.entity_id, i.relation) for i in fu.items) == [(d.PLUG_LOAD, "SEPARATE_DEVICE"), (d.TV_POWER, "SAME_DEVICE")]
    assert fu.evidence == "SEPARATE_NOT_COUNTED"
    lines = tr.followup_lines(sc, now=h.at(12))
    oracle.lines_ok(lines)
    assert lines[-1].template == "TR_FU_SEPARATE_NOT_COUNTED"


# --------------------------------------------------------------------------- after Bedrock's delta-1 review (N2), post-code

def test_d1_37_a_readable_conflicting_separate_report_counts(tmp_path):
    """N2 / run-3 O131 ('conflicting' in _counted): spec 4.2 counts supporting OR conflicting.  The TV's own sensor says "off" and
    Plug B says "on" after the command, so TV A power is disputed and both items are conflicting."""
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load="off", tv_power="off"), "s0",
                events=[d.cmd(d.TV_MEDIA, h.at(2), "media_player")])
    s1 = d.snap([h.st(d.PLUG_LOAD, "on", h.at(8)), h.st(d.TV_POWER, "off", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    fu = tr.followups(sc, now=h.at(12))[0]
    later = sorted((i.entity_id, i.relation, i.placement) for i in fu.items)
    assert later == [(d.PLUG_LOAD, "SEPARATE_DEVICE", "conflicting"), (d.TV_POWER, "SAME_DEVICE", "conflicting")]
    assert fu.evidence == "SEPARATE_DEVICE_AFTER" and fu.outcome == "UNVERIFIED"
    lines = tr.followup_lines(sc, now=h.at(12))
    oracle.lines_ok(lines)
    assert lines[-1].template == "TR_FU_SEPARATE"
