"""DI-2 (offline household awareness): per-source and per-device staleness, the kernel as the only judge (spec 4.2; plan HH-11..19),
and the one additive M1 helper ``timeline.observation_details``.  Written before the code."""
from __future__ import annotations

import ast
from fractions import Fraction
from pathlib import Path

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers, household
from guppi.awareness import timeline as tl
from guppi.kernel import Reason

SRC = Path(__file__).resolve().parents[2] / "src" / "guppi" / "awareness"


def _point(sc, target, now):
    roots = {r.source_id: r.device_id for r in sc.routes.values()}
    return tl.observe(sc.kernel, *target, now=now, roots=roots, upto_seq=sc.steps[-1].last_seq, steps=sc.steps)


def test_observation_details_covers_every_considered_observation_with_its_source_value_and_time(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_e="on", switch_f="off"))),
                            (h.at(200), h.snap([h.st("media_player.tv_a", "playing", h.at(195))], sid="s2"))])
    for target in (("tv_a", "draw_w"), ("lamp_e", "power"), ("tv_a", "media_state")):
        p = _point(sc, target, h.at(200))
        details = tl.observation_details(sc.kernel, p)
        ids = sorted((*p.supporting, *p.conflicting, *(i for i, _ in p.excluded)))
        assert [d.obs_id for d in details] == ids
        for d in details:
            assert d.source_id == sc.kernel.explain(d.obs_id).observation["source_id"]
            assert d.placement in ("supporting", "conflicting", "excluded")
            assert (d.reason is None) == (d.placement != "excluded")
    draw = tl.observation_details(sc.kernel, _point(sc, ("tv_a", "draw_w"), h.at(200)))
    assert [(d.value, d.placement, d.reason, d.observed_at) for d in draw] == [(Fraction(80), "excluded", Reason.TTL_EXPIRED, h.at(0))]
    lamp = tl.observation_details(sc.kernel, _point(sc, ("lamp_e", "power"), h.at(10)))
    assert sorted(d.value for d in lamp) == [False, True]


def test_hh11_all_fresh_every_source_and_device_current(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), tv_power="on")))])
    f = household.staleness(sc, now=h.at(10))
    assert {s: x.verdict for s, x in f.sources.items()} == {
        "sim.media_player.tv_a": "CURRENT", "sim.binary_sensor.tv_a_power": "CURRENT", "sim.binary_sensor.plug_b_load": "CURRENT",
        "sim.sensor.plug_b_power": "CURRENT", "sim.light.lamp_c": "CURRENT", "sim.light.lamp_c#assumed": "NO_REPORT",
        "sim.media_player.spk_d": "CURRENT", "sim.light.lamp_e": "CURRENT", "sim.binary_sensor.switch_f_load": "CURRENT"}
    assert f.entities["light.lamp_c"] == "CURRENT"                      # the silent #assumed route does not make the lamp stale
    assert {d: x.verdict for d, x in f.devices.items()} == {d: "CURRENT" for d in h.DEVICES}
    assert f.devices["dev_tv_a"].newest == h.at(0)
    lines = answers.freshness_lines(sc, now=h.at(10))
    oracle.lines_ok(lines)
    assert '"TV A": 2 of 2 reporting entities current; newest report 10 s ago (2026-11-01T20:00:00Z).' in [x.text for x in lines]


def test_hh12_one_stale_source_makes_its_device_partly_current_and_leaves_others_alone(tmp_path):
    later = [s for s in h.fresh_all(h.at(175), tv_power="on") if s["entity_id"] != "sensor.plug_b_power"]
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), tv_power="on"))), (h.at(180), h.snap(later, sid="s2"))])
    f = household.staleness(sc, now=h.at(180))
    watts = f.sources["sim.sensor.plug_b_power"]
    assert (watts.verdict, watts.reason, watts.observed_at) == ("STALE", Reason.TTL_EXPIRED, h.at(0))
    assert "GAP" in watts.flags
    assert f.devices["dev_plug_b"].verdict == "PARTLY_CURRENT"
    assert f.devices["dev_tv_a"].verdict == "CURRENT"
    lines = answers.freshness_lines(sc, now=h.at(180))
    oracle.lines_ok(lines)
    texts = [x.text for x in lines]
    assert '"sensor.plug_b_power": too old to describe now (last report 3 min ago, 2026-11-01T20:00:00Z).' in texts
    assert 'Note: "sensor.plug_b_power" was missing from the latest snapshot.' in texts


def test_hh13_a_report_resent_unchanged_goes_stale_and_is_flagged(tmp_path):
    keep = h.st("sensor.plug_b_power", "80", h.at(0))
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0)))), (h.at(180), h.snap(h.fresh_all(h.at(175), draw=None) + [keep], sid="s2")),
                            (h.at(300), h.snap(h.fresh_all(h.at(295), draw=None) + [keep], sid="s3"))])
    w = household.staleness(sc, now=h.at(300)).sources["sim.sensor.plug_b_power"]
    assert w.verdict == "STALE" and "REPORT_REPEATED_UNCHANGED" in w.flags


def test_hh14_a_gap_is_shown_and_the_kernel_decides_current_or_stale(tmp_path):
    later = [s for s in h.fresh_all(h.at(25)) if s["entity_id"] != "light.lamp_e"]
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0)))), (h.at(30), h.snap(later, sid="s2"))])
    early = household.staleness(sc, now=h.at(30)).sources["sim.light.lamp_e"]
    assert early.verdict == "CURRENT" and "GAP" in early.flags
    late = household.staleness(sc, now=h.at(200)).sources["sim.light.lamp_e"]
    assert late.verdict == "STALE"


def test_hh15_no_report_and_no_reports(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), switch_f=None)))])
    f = household.staleness(sc, now=h.at(10))
    assert f.sources["sim.binary_sensor.switch_f_load"].verdict == "NO_REPORT"
    assert f.sources["sim.binary_sensor.tv_a_power"].verdict == "NO_REPORT"
    assert f.devices["dev_switch_f"].verdict == "NO_REPORTS" and f.devices["dev_switch_f"].newest is None
    assert f.devices["dev_tv_a"].verdict == "PARTLY_CURRENT"            # its power sensor never reported
    lines = answers.freshness_lines(sc, now=h.at(10))
    oracle.lines_ok(lines)
    assert '"Switch F": no reports yet.' in [x.text for x in lines]
    assert '"binary_sensor.switch_f_load": no report yet.' in [x.text for x in lines]


def test_hh16_a_clock_ahead_report_is_never_fresher_than_receipt(tmp_path):
    states = h.fresh_all(h.at(0), lamp_e=None)
    states.append(h.st("light.lamp_e", "on", h.at(605)))
    sc = h.scene(tmp_path, [(h.at(5), h.snap(states))])
    s = household.staleness(sc, now=h.at(10)).sources["sim.light.lamp_e"]
    # edited after the code (disclosed): the kernel has no usable time for a clock-ahead report (None, shown "time unknown"), and the
    # check now reads this source's own placement, not the projection's (another source supports it)
    assert s.observed_at is None or s.observed_at <= h.at(5)
    mine = [d for d in tl.observation_details(sc.kernel, _point(sc, ("lamp_e", "power"), h.at(10))) if d.source_id == "sim.light.lamp_e"]
    assert mine and all(d.placement == "excluded" for d in mine)
    assert s.verdict == "UNREADABLE" and s.verdict != "CURRENT"


def test_hh17_missing_or_naive_time_is_never_current(tmp_path):
    states = h.fresh_all(h.at(0), lamp_e=None, switch_f=None)
    states += [h.st("light.lamp_e", "on", None), h.st("binary_sensor.switch_f_load", "on", "2026-11-01T20:00:00")]
    sc = h.scene(tmp_path, [(h.at(5), h.snap(states))])
    f = household.staleness(sc, now=h.at(10))
    for sid in ("sim.light.lamp_e", "sim.binary_sensor.switch_f_load"):
        assert f.sources[sid].verdict not in ("CURRENT", "NO_REPORT"), f.sources[sid]
    lines = answers.freshness_lines(sc, now=h.at(10))
    oracle.lines_ok(lines)


def test_hh18_a_quarantined_entity_is_set_aside_and_an_earlier_counted_report_is_disclosed(tmp_path):
    import json
    changed = json.loads(json.dumps(list(h.DEVICES.values())))
    changed[0]["identifiers"] = [["cast", "00000000-0000-4000-8000-0000000000ff"]]
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")),
                            (h.at(35), h.snap(h.fresh_all(h.at(30)), sid="s2", devices=changed))])
    f = household.staleness(sc, now=h.at(40))
    media = f.sources["sim.media_player.tv_a"]
    assert (media.verdict, media.reason, media.kernel_verdict) == ("SET_ASIDE", "IDENTITY_CHANGED", "CURRENT")
    assert f.devices["dev_tv_a"].verdict != "CURRENT"
    lines = answers.freshness_lines(sc, now=h.at(40))
    oracle.lines_ok(lines)
    texts = [x.text for x in lines]
    assert '"media_player.tv_a": set aside: its device identity changed.' in texts
    assert "Note: an earlier report from \"media_player.tv_a\", received before it was set aside, still counts in the kernel's answer." in texts


def test_hh19_di2_code_computes_no_freshness_of_its_own():
    for name in ("household.py", "answers.py"):
        tree = ast.parse((SRC / name).read_text())
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        assert not names & {"timedelta", "total_seconds", "ttl_seconds", "ttl", "max_ttl_seconds"}, (name, names & {"timedelta", "total_seconds"})
        assert "ttl" not in {k.arg for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords}
