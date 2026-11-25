"""DI-3 (offline observation tracking): POST-CODE tests, written after mutation run 1 (5885d05) to close the fixture gaps it found.
They pin behavior the spec already requires; they are not independent of the code."""
from __future__ import annotations

import dataclasses

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import tracking as tr

SPEC_VERDICT_WORDS = {"CURRENT": "current", "DISPUTED": "disputed", "STALE": "too old to describe now",
                      "FRESHNESS_UNCERTAIN": "freshness uncertain", "SUPERSEDED": "replaced by a newer item", "UNREADABLE": "unreadable",
                      "EXCLUDED": "excluded", "NO_REPORT": "no report", "SET_ASIDE": "set aside"}


def test_pc1_an_agreeing_assumption_from_another_device_is_not_counted(tmp_path):
    man = h.manifest_with_assumed("sim.binary_sensor.plug_b_load")
    states = h.fresh_all(h.at(0), media=None, draw=None, load=None, tv_power="on")
    states.append(h.st(d.PLUG_LOAD, "on", h.at(0), assumed=True))
    sc = h.scene(tmp_path, [(h.at(5), d.snap(states, "s0"))], man=man)
    pb = tr.power_basis(sc, "tv_a", now=h.at(10))
    assert (pb.verdict, pb.devices) == ("ONE_DEVICE", ("dev_tv_a",))


def test_pc2_an_unverified_root_is_never_separate_and_never_counted(tmp_path, monkeypatch):
    """Unreachable through replay today (it refuses DEVICE_MISMATCH entries), so the verified-root map is emptied here."""
    s0 = d.snap(h.fresh_all(h.at(0), media=None, draw=None, load="off", tv_power="on"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2))])
    s1 = d.snap([h.st(d.PLUG_LOAD, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    monkeypatch.setattr(tr, "verified_roots", lambda steps: {})
    fu = tr.followups(sc, now=h.at(12))[0]
    assert [i.relation for i in fu.items] == ["ROOT_UNVERIFIED"] and fu.evidence == "DERIVED_ONLY"
    lines = tr.followup_lines(sc, now=h.at(12))
    oracle.lines_ok(lines)
    assert "TR_ITEM_UNVERIFIED" in [x.template for x in lines]
    sc2 = h.scene(tmp_path / "b", [(h.at(5), d.snap(h.fresh_all(h.at(0), media=None, draw=None, load=None, tv_power="on"), "s0"))])
    pb = tr.power_basis(sc2, "tv_a", now=h.at(10))
    assert (pb.verdict, pb.devices) == ("UNVERIFIED_DEVICE", ())
    pl = tr.power_lines(sc2, "tv_a", now=h.at(10))
    oracle.lines_ok(pl)
    assert [x.template for x in pl] == ["TR_PWR_UNVERIFIED"]


def test_pc3_verdict_words_match_the_spec_and_stale_is_rendered(tmp_path):
    assert tr._VERDICT_WORD == SPEC_VERDICT_WORDS
    sched = [(h.at(10 * i + 5), d.snap(h.fresh_all(h.at(10 * i), tv_power="on" if i == 0 else None), f"s{i}")) for i in range(3)]
    sc = h.scene(tmp_path, sched)
    lines = tr.silence_lines(sc, now=h.at(400))
    oracle.lines_ok(lines)
    x = next(x for x in lines if x.template == "TR_SILENT" and '"binary_sensor.tv_a_power"' in x.text)
    assert dict(x.slots)["verdict"] == "too old to describe now" and dict(x.slots)["n"] == "2"


def test_pc4_silent_hub_assumption_and_never_lines(tmp_path):
    steps = []
    for i in range(3):
        states = h.fresh_all(h.at(10 * i), tv_power="on", lamp_c="on" if i > 0 else None)
        if i == 0:
            states.append(h.st(d.LAMP_C, "on", h.at(0), assumed=True))
        steps.append((h.at(10 * i + 5), d.snap(states, f"s{i}")))
    sc = h.scene(tmp_path, steps)
    s = tr.silence(sc, now=h.at(30))[d.SRC[d.LAMP_C] + "#assumed"]
    assert (s.verdict, s.basis, s.siblings) == ("SILENT", "ASSUMED", ((d.SRC[d.LAMP_C], "MEASURED"),))
    lines = tr.silence_lines(sc, now=h.at(30))
    oracle.lines_ok(lines)
    x = next(x for x in lines if x.template == "TR_SILENT_ASSUMED")
    assert x.kind == "ESTIMATED"
    sib = lines[lines.index(x) + 1]
    assert sib.template == "TR_SIBLINGS" and "the hub's assumption" not in sib.text
    sc2 = h.scene(tmp_path / "b", [(h.at(5), d.snap(h.fresh_all(h.at(0), lamp_e=None), "s0")), (h.at(15), d.bad())])
    never = {x.template: x for x in tr.silence_lines(sc2, now=h.at(20)) if x.template.startswith("TR_NEVER")}
    assert dict(never["TR_NEVER"].slots)["n"] == "1" and '"light.lamp_c"' in never["TR_NEVER_ASSUMED"].text


def test_pc5_a_sibling_that_arrived_in_only_one_later_snapshot_counts(tmp_path):
    sched = [(h.at(10 * i + 5), d.snap(h.fresh_all(h.at(10 * i), tv_power="on" if i == 0 else None,
                                                     load="on" if i in (0, 2) else None), f"s{i}")) for i in range(4)]
    s = tr.silence(h.scene(tmp_path, sched), now=h.at(40))[d.SRC[d.TV_POWER]]
    assert d.SRC[d.PLUG_LOAD] in dict(s.siblings)


def test_pc6_time_boundaries(tmp_path):
    s0 = d.snap([h.st(d.LAMP_C, "on", h.at(3)), h.st(d.TV_POWER, "on", h.at(4))], "s0",
                events=[d.cmd(d.LAMP_C, h.at(3)), d.cmd(d.TV_MEDIA, h.at(3))])
    sc = h.scene(tmp_path, [(h.at(5), s0)])
    lamp, tv = tr.followups(sc, now=h.at(8))
    assert lamp.evidence == "NONE_AFTER"                       # observed exactly at the command time: not after
    assert [(i.entity_id, i.relation) for i in tv.items] == [(d.TV_POWER, "SAME_DEVICE")]     # same snapshot, later: after


def test_pc7_item_text_is_exact(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), media="off", draw=None, load="off"), "s0", events=[d.cmd(d.TV_MEDIA, h.at(2))])
    s1 = d.snap([h.st(d.PLUG_LOAD, "on", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    sep = next(x for x in tr.followup_lines(sc, now=h.at(12)) if x.template == "TR_ITEM_SEPARATE")
    assert sep.text == '"TV A" power: "binary_sensor.plug_b_load", on a separate device ("Plug B"), reported "on" (2026-11-01T20:00:08Z).'


def test_pc8_command_without_target_and_device_fallbacks(tmp_path):
    ev = {"type": "call_service", "domain": "x", "at": h.at(2).isoformat()}
    sc = h.scene(tmp_path, [(h.at(5), d.snap(h.fresh_all(h.at(0)), "s0", events=[ev]))])
    fu = tr.followups(sc, now=h.at(8))[0]
    assert (fu.entity_id, fu.evidence) == (None, "NOT_TRACKED")
    lines = tr.followup_lines(sc, now=h.at(8))
    oracle.lines_ok(lines)
    assert lines[0].text.startswith('A command was recorded for "" (')
    assert tr._device(sc, "dev_nope") == '"dev_nope"' and tr._device(sc, None) == '""'


def test_pc9_structures_are_frozen():
    for cls in (tr.SourceSilence, tr.FollowupItem, tr.Followup, tr.MediaItem, tr.PowerBasis):
        assert cls.__dataclass_params__.frozen, cls
    assert all(dataclasses.is_dataclass(c) for c in (tr.SourceSilence, tr.PowerBasis))


def test_pc10_an_invalid_value_after_a_command_is_unreadable_never_a_value(tmp_path):
    """Found while closing O164 (post-code): the first version showed the kernel-invalid value as 'reported "banana"'."""
    s0 = d.snap(h.fresh_all(h.at(0)), "s0", events=[d.cmd(d.LAMP_C, h.at(2))])
    s1 = d.snap([h.st(d.LAMP_C, "banana", h.at(8))], "s1")
    sc = h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])
    lines = tr.followup_lines(sc, now=h.at(12))
    oracle.lines_ok(lines)
    assert [x.template for x in lines] == ["TR_CMD", "TR_ITEM_UNREADABLE", "TR_FU_DERIVED"]
    assert "banana" not in " ".join(x.text for x in lines)
