"""DI-3 (offline observation tracking): per-source silence across a snapshot sequence (spec 4.1; plan T3-1..7).  Written before the code."""
from __future__ import annotations

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import tracking as tr


def _seq(tmp_path, per_step, *, refuse=(), man=None):
    """per_step: list of state lists; step i is received at t+10*i+5, its states observed at t+10*i."""
    sched = []
    for i, states in enumerate(per_step):
        sched.append((h.at(10 * i + 5), d.bad() if i in refuse else d.snap(states, f"s{i}")))
    return h.scene(tmp_path, sched, man=man)


def test_t3_1_everyone_reporting(tmp_path):
    # post-code correction: the first version left binary_sensor.tv_a_power out (fresh_all's default), contrary to the plan's setup
    sc = _seq(tmp_path, [h.fresh_all(h.at(10 * i), tv_power="on") for i in range(3)])
    sil = tr.silence(sc, now=h.at(30))
    measured = {s: v for s, v in sil.items() if not s.endswith("#assumed")}
    assert measured and all(v.verdict == "REPORTING" and v.silent_steps == 0 for v in measured.values())
    lines = tr.silence_lines(sc, now=h.at(30))
    oracle.lines_ok(lines)
    assert not any(x.template in ("TR_SILENT", "TR_SILENT_ASSUMED") for x in lines)


def _tv_power_once(i):
    return h.fresh_all(h.at(10 * i), tv_power="on" if i == 0 else None)


def test_t3_2_tv_power_silent_while_siblings_report(tmp_path):
    sc = _seq(tmp_path, [_tv_power_once(i) for i in range(4)])
    s = tr.silence(sc, now=h.at(40))[d.SRC[d.TV_POWER]]
    assert (s.verdict, s.last_step, s.silent_steps, s.refused_steps) == ("SILENT", 0, 3, 0)
    sib = dict(s.siblings)
    assert {d.SRC[d.TV_MEDIA], d.SRC[d.PLUG_LOAD], d.SRC[d.PLUG_DRAW]} <= set(sib)
    assert all(b == "MEASURED" for b in sib.values())
    lines = tr.silence_lines(sc, now=h.at(40))
    tids = oracle.lines_ok(lines)
    i = tids.index("TR_SILENT")
    assert '"binary_sensor.tv_a_power"' in lines[i].text and "the kernel's freshness verdict" in lines[i].text
    assert dict(lines[i].slots)["verdict"] == "current"              # still inside its TTL: the kernel's word is kept
    assert tids[i + 1] == "TR_SIBLINGS"


def test_t3_3_refused_steps_are_not_silence(tmp_path):
    sc = _seq(tmp_path, [_tv_power_once(i) for i in range(4)], refuse={2})
    s = tr.silence(sc, now=h.at(40))[d.SRC[d.TV_POWER]]
    assert (s.verdict, s.silent_steps, s.refused_steps) == ("SILENT", 2, 1)
    assert "TR_REFUSED_AFTER" in oracle.lines_ok(tr.silence_lines(sc, now=h.at(40)))


def test_t3_4_never_reported(tmp_path):
    sc = _seq(tmp_path, [h.fresh_all(h.at(10 * i), lamp_e=None) for i in range(3)])
    s = tr.silence(sc, now=h.at(30))["sim.light.lamp_e"]
    assert (s.verdict, s.last_step, s.silent_steps) == ("NEVER_REPORTED", None, 3)
    lines = tr.silence_lines(sc, now=h.at(30))
    assert any(x.template == "TR_NEVER" and '"light.lamp_e"' in x.text for x in lines)
    oracle.lines_ok(lines)


def test_t3_5_silent_inside_ttl_keeps_the_kernel_verdict(tmp_path):
    sc = _seq(tmp_path, [_tv_power_once(i) for i in range(3)])
    s = tr.silence(sc, now=h.at(30))[d.SRC[d.TV_POWER]]
    assert s.verdict == "SILENT" and s.kernel_verdict == "CURRENT"
    for x in tr.silence_lines(sc, now=h.at(30)):
        said = oracle.bare(x.text).lower()
        assert "stale" not in said and "failed" not in said and "offline" not in said
        if '"binary_sensor.tv_a_power"' in x.text:
            assert "too old" not in said
    late = tr.silence(sc, now=h.at(400))[d.SRC[d.TV_POWER]]
    assert late.verdict == "SILENT" and late.kernel_verdict == "STALE"          # the kernel judges age, not DI-3


def test_t3_6_assumed_sibling_is_named_as_an_assumption(tmp_path):
    steps = []
    for i in range(3):
        states = h.fresh_all(h.at(10 * i), lamp_c="on" if i == 0 else None)
        if i > 0:
            states.append(h.st(d.LAMP_C, "on", h.at(10 * i), assumed=True))
        steps.append(states)
    sc = _seq(tmp_path, steps)
    s = tr.silence(sc, now=h.at(30))[d.SRC[d.LAMP_C]]
    assert s.verdict == "SILENT" and dict(s.siblings) == {d.SRC[d.LAMP_C] + "#assumed": "ASSUMED"}
    lines = tr.silence_lines(sc, now=h.at(30))
    oracle.lines_ok(lines)
    sib = [x for x in lines if x.template == "TR_SIBLINGS" and '"Lamp C"' in x.text]
    assert sib and "the hub's assumption" in sib[0].text and "report" not in oracle.bare(sib[0].text).split(":")[1]


def test_t3_7_every_snapshot_refused(tmp_path):
    sc = _seq(tmp_path, [[], [], []], refuse={0, 1, 2})
    sil = tr.silence(sc, now=h.at(30))
    assert sil and all((v.verdict, v.silent_steps, v.refused_steps) == ("NEVER_REPORTED", 0, 3) for v in sil.values())
    oracle.lines_ok(tr.silence_lines(sc, now=h.at(30)))
