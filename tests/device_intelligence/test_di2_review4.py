"""DI-2 (offline household awareness): tests added after Bedrock's re-check 4 of PR-B 95c174e / efd4101 (recheck4 sha 6b1f3639...),
written and pushed before the fix they check (red first).  Plan row HH-21h: when the value behind an M1 STALE / OBS_* line in an
``is_on`` answer is not measured (a hub assumption), DI-2 replaces that M1 line with its own lines (decision D-DI2-5; explain.py stays
byte-identical, HH-44): a stale assumption is ESTIMATED and says "assumed", never "reported" or "reading"; an OBS_* line counts and
times the measured supporting sources only, and the agreeing assumption is its own ESTIMATED line.  Scenes V13 (and HH-21g (3)),
V20, V21 and an OBS_MEDIA variant.  Written by GUPPI Lead's builder from the recheck4.md text only; no Bedrock probe file was used.
Synthetic fixtures only; no network, no device."""
from __future__ import annotations

import re

import di2_answers as oracle
import di2_world as h
import test_di2_review3 as r3
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.kernel import Status

LAMP = "light.lamp_c"
LAMP_T = ("lamp_c", "power")
TV_T = ("tv_a", "power")
TV_POWER = "binary_sensor.tv_a_power"
M1_VALUE_LINES = ("STALE", "OBS_REPORTED", "OBS_AGREE", "OBS_SAME_DEVICE", "OBS_MEDIA")
REPORT_WORDS = re.compile(r"\b(report|reports|reported|reading|readings)\b", re.IGNORECASE)


def _texts(lines):
    return [(x.kind, x.template, x.text) for x in lines]


def _all(ans):
    return [ans.short, *ans.lines]


def _v21(tmp_path):
    """V21 (shipped fixture): measured "on" at t+8, then the hub's #assumed "on" at t+12."""
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8))])),
                              (h.at(14), h.snap([h.st(LAMP, "on", h.at(12), assumed=True)], sid="s2"))])


def _v20(tmp_path, *, assumed=True):
    """V20 (test-local manifest_with_assumed, as HH-21e): measured plug load "off" at t+8 plus TV power "off" at t+12."""
    man = h.manifest_with_assumed("sim." + TV_POWER) if assumed else None
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st("binary_sensor.plug_b_load", "off", h.at(8)),
                                                 h.st(TV_POWER, "off", h.at(12), assumed=assumed)]))], man=man)


def _media(tmp_path):
    """OBS_MEDIA variant: measured Cast "playing" at t+8, then the hub's #assumed "playing" at t+12."""
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st("media_player.tv_a", "playing", h.at(8))])),
                              (h.at(14), h.snap([h.st("media_player.tv_a", "playing", h.at(12), assumed=True)], sid="s2"))],
                   man=h.manifest_with_assumed("sim.media_player.tv_a"))


# --------------------------------------------------------------------------- R4-B1: a stale hub assumption (V13, HH-21g (3))

def test_hh21h_v13_the_whole_answer_shows_no_m1_stale_line_for_a_stale_hub_assumption(tmp_path):
    sc = r3._v13(tmp_path)
    ans = answers.is_on(sc, h.layout(), "lamp_c", now=h.at(205))
    oracle.is_on_ok(ans)
    assert ans.short.template == "HH_SHORT_STALE_ASSUMED"
    stale = [x for x in ans.lines if x.subject == LAMP_T and x.template in ("STALE", "HH_M1_STALE_ASSUMED")]
    assert _texts(stale) == [("ESTIMATED", "HH_M1_STALE_ASSUMED",
                              '"Lamp C" power: the hub last assumed "on" 3 min ago (2026-11-01T20:00:08Z); it was not measured, '
                              'and it is too old to describe now.')]
    for x in _all(ans):                 # every line, M1's included (re-check 4: HH-21g (9) skipped M1 lines)
        assert x.kind != "OBSERVED", x
        assert x.template not in M1_VALUE_LINES, x
    assert [x.template for x in ans.explanation.lines] == [x.template for x in ans.lines[:len(ans.explanation.lines)]]
    assert "STALE" not in [x.template for x in ans.explanation.lines]


def test_hh21h_hh21g_3_scene_a_stale_assumed_tv_power_is_not_last_reported(tmp_path):
    sc = r3._tv(tmp_path / "a", [h.st(TV_POWER, "off", h.at(8), assumed=True)])
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(205))
    oracle.is_on_ok(ans)
    stale = [x for x in ans.lines if x.subject == TV_T and x.template in ("STALE", "HH_M1_STALE_ASSUMED")]
    assert _texts(stale) == [("ESTIMATED", "HH_M1_STALE_ASSUMED",
                              '"TV A" power: the hub last assumed "off" 3 min ago (2026-11-01T20:00:08Z); it was not measured, '
                              'and it is too old to describe now.')]
    assert not [x for x in ans.lines if x.subject == TV_T and x.kind == "OBSERVED"]


def test_hh21h_control_a_stale_measured_report_keeps_m1_stale_verbatim(tmp_path):
    sc = r3._v13(tmp_path, assumed=False)
    ans = answers.is_on(sc, h.layout(), "lamp_c", now=h.at(205))
    oracle.is_on_ok(ans)
    m1 = answers.m1_explain(sc, "lamp_c", now=h.at(205), prop="power")
    assert ans.explanation == m1 and ans.lines[:len(m1.lines)] == m1.lines
    assert _texts([x for x in ans.lines if x.template == "STALE"]) == [
        ("OBSERVED", "STALE", '"Lamp C" power last reported "on" 3 min ago (2026-11-01T20:00:08Z); that reading is too old to describe now.')]


# --------------------------------------------------------------------------- R4-B2: a fresh assumption agreeing with a measured value

def test_hh21h_v21_same_device_counts_and_times_the_measured_report_only(tmp_path):
    sc = _v21(tmp_path)
    p = hh.point(sc, LAMP_T, h.at(20))
    assert (p.status, p.agreeing_sources, p.same_root_only) == (Status.KNOWN, 2, True)
    ans = answers.is_on(sc, h.layout(), "lamp_c", now=h.at(20))
    oracle.is_on_ok(ans)
    assert ans.short.template == "HH_SHORT_REPORTED"          # rests on the measured report (O205: OBS_SAME_DEVICE is an OBS head)
    assert ans.short.text == '"Lamp C" power was reported "on"; the readings are below.'
    obs = [x for x in ans.lines if x.subject == LAMP_T and (x.template in M1_VALUE_LINES or x.template.startswith("HH_M1_"))]
    assert _texts(obs) == [
        ("OBSERVED", "HH_M1_OBS_MEASURED", '"Lamp C" power reported "on" (12 s ago, 2026-11-01T20:00:08Z); measured sources counted: 1.'),
        ("ESTIMATED", "HH_M1_OBS_ASSUMED", '"Lamp C" power: the hub\'s assumption "on" (8 s ago, 2026-11-01T20:00:12Z) agrees; it was not '
                                           'measured and is not counted as a source.')]
    assert ans.explanation.headline == obs[0]
    assert "OBS_SAME_DEVICE" not in [x.template for x in ans.explanation.lines]


def test_hh21h_v20_agree_counts_and_times_the_measured_report_only(tmp_path):
    sc = _v20(tmp_path)
    p = hh.point(sc, TV_T, h.at(20))
    assert (p.status, p.agreeing_sources, p.independent_roots) == (Status.KNOWN, 2, 2)
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    assert ans.short.template == "HH_SHORT_REPORTED_UNCERTAIN"
    obs = [x for x in ans.lines if x.subject == TV_T and (x.template in M1_VALUE_LINES or x.template.startswith("HH_M1_"))]
    assert _texts(obs) == [
        ("OBSERVED", "HH_M1_OBS_MEASURED", '"TV A" power reported "off" (12 s ago, 2026-11-01T20:00:08Z); measured sources counted: 1.'),
        ("ESTIMATED", "HH_M1_OBS_ASSUMED", '"TV A" power: the hub\'s assumption "off" (8 s ago, 2026-11-01T20:00:12Z) agrees; it was not '
                                           'measured and is not counted as a source.')]
    tids = [x.template for x in ans.lines]
    assert "OBS_AGREE" not in tids and tids[tids.index("HH_M1_OBS_ASSUMED") + 1] == "NOTE_ONE_EXPORT"     # M1's caveat stays


def test_hh21h_v20_control_two_measured_sources_keep_m1_obs_agree_verbatim(tmp_path):
    sc = _v20(tmp_path, assumed=False)
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    m1 = answers.m1_explain(sc, "tv_a", now=h.at(20), prop="power")
    assert ans.explanation == m1 and ans.lines[:len(m1.lines)] == m1.lines
    assert [x.template for x in m1.lines if x.subject == TV_T and x.template.startswith("OBS_")] == ["OBS_AGREE"]
    assert not [x for x in ans.lines if x.template.startswith("HH_M1_")]


def test_hh21h_media_session_counts_and_times_the_measured_report_only(tmp_path):
    sc = _media(tmp_path)
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    obs = [x for x in ans.lines if x.subject == ("tv_a", "media_state") and (x.template in M1_VALUE_LINES or x.template.startswith("HH_M1_"))]
    assert _texts(obs) == [
        ("OBSERVED", "HH_M1_OBS_MEDIA_MEASURED", '"TV A" media app reports "playing" (12 s ago, 2026-11-01T20:00:08Z); measured sources '
                                                 'counted: 1. This is the media session, not the power state.'),
        ("ESTIMATED", "HH_M1_OBS_ASSUMED", '"TV A" media state: the hub\'s assumption "playing" (8 s ago, 2026-11-01T20:00:12Z) agrees; '
                                           'it was not measured and is not counted as a source.')]


def test_hh21h_a_measured_pair_on_one_device_keeps_m1_obs_same_device(tmp_path):
    """Control for the OBS_SAME_DEVICE branch: two measured reports on Lamp C's device are not replaced."""
    sc = h.scene(tmp_path, [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8)), h.st("light.lamp_e", "off", h.at(8))]))])
    for res in sorted(hh.resources(sc)):
        ans = answers.is_on(sc, h.layout(), res, now=h.at(20))
        oracle.is_on_ok(ans)
        m1 = answers.m1_explain(sc, res, now=h.at(20), **({"prop": "power"} if ans.short.template != "HH_SHORT_NO_POWER" else {}))
        assert ans.explanation == m1 and ans.lines[:len(m1.lines)] == m1.lines, res


# --------------------------------------------------------------------------- property: every line, M1's included

def _measured_times(sc, target, now):
    p = hh.point(sc, target, now)
    return p, [d for d in hh.supporting_details(sc, p) if hh._basis(d) == "MEASURED"]


def test_hh21h_property_no_line_shows_an_assumed_value_as_observed(tmp_path):
    """Assumed-only scenes (re-check 3 HH-21g (9) set): no line of any is_on answer about Lamp C power, DI-2 or M1, is OBSERVED or an
    M1 value line.  Mixed scenes (V20, V21, media): every OBSERVED value line about the subject counts and times measured sources only."""
    only = [(r3._v13(tmp_path / "v13"), h.at(205)), (r3._invalid(tmp_path / "inv"), h.at(35)),
            (r3._superseded(tmp_path / "sup"), h.at(205)), (r3._superseded(tmp_path / "sup2"), h.at(20)),
            (r3._held(tmp_path / "held"), h.at(20)), (r3._repeated(tmp_path / "rep"), h.at(20)),
            (h.scene(tmp_path / "fresh", [(h.at(10), h.snap([r3._assumed("on", h.at(8))]))]), h.at(20))]
    for sc, now in only:
        for res in sorted(hh.resources(sc)):
            ans = answers.is_on(sc, h.layout(), res, now=now)
            oracle.is_on_ok(ans)
            for x in (*_all(ans), *ans.explanation.lines):
                if x.subject == LAMP_T:
                    assert x.kind != "OBSERVED" and x.template not in M1_VALUE_LINES, x
    for sc, res, target in ((_v21(tmp_path / "v21"), "lamp_c", LAMP_T), (_v20(tmp_path / "v20"), "tv_a", TV_T),
                            (_media(tmp_path / "media"), "tv_a", ("tv_a", "media_state"))):
        ans = answers.is_on(sc, h.layout(), res, now=h.at(20))
        _, measured = _measured_times(sc, target, h.at(20))
        assert measured
        newest = max(d.observed_at for d in measured).strftime("%Y-%m-%dT%H:%M:%SZ")
        for x in (*ans.lines, *ans.explanation.lines):
            if x.subject == target and x.kind == "OBSERVED":
                slots = dict(x.slots)
                assert x.template.startswith("HH_M1_OBS_"), x
                assert slots["time"] == newest and slots["n"] == str(len({d.source_id for d in measured})), x
            if x.subject == target and x.kind == "ESTIMATED":
                assert not REPORT_WORDS.search(x.text), x


def test_hh21h_supporting_details_are_the_points_supporting_observations(tmp_path):
    sc = _v21(tmp_path)
    p = hh.point(sc, LAMP_T, h.at(20))
    got = hh.supporting_details(sc, p)
    assert sorted(d.obs_id for d in got) == sorted(p.supporting)
    assert sorted((d.source_id, hh._basis(d)) for d in got) == [("sim.light.lamp_c", "MEASURED"), ("sim.light.lamp_c#assumed", "ASSUMED")]


# --------------------------------------------------------------------------- post-code (after mutation run 12; disclosed)

def test_hh21h_post_code_newest_time_is_the_latest_and_skips_missing_times():
    """Post-code (run 12 survivor O495, `_newest` max -> min): with two measured supporting observations the measured-only line
    must show the newer time; a detail with no usable time is skipped, and none at all gives None ("time unknown")."""
    import types
    from datetime import timedelta
    d = [types.SimpleNamespace(observed_at=h.at(8)), types.SimpleNamespace(observed_at=None), types.SimpleNamespace(observed_at=h.at(3))]
    assert answers._newest(d) == h.at(8)
    assert answers._newest(d[::-1]) == h.at(8)
    assert answers._newest([types.SimpleNamespace(observed_at=None)]) is None
    assert answers._newest([]) is None
    assert answers._newest([types.SimpleNamespace(observed_at=h.at(1) + timedelta(seconds=1))]) == h.at(2)
