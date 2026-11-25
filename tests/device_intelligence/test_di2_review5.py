"""DI-2 (offline household awareness): tests added after Bedrock's re-check 5 of PR-B eec03f5 / 2c2811b (recheck5 sha f4a9afee...),
written and committed before the fix they check (red first).  They check spec principle 1 as it stands at 02c2140 ("no line gives
an assumption's time as an observation time"); no spec or plan change (no new plan row; PR #36 untouched).  R5-B1: a KNOWN projection side (spec 4.3 "Side basis") rests on a measured report, so when an agreeing hub
assumption is newer the side must be dated by the newest MEASURED supporting observation, not by the newest claim of either kind
(``observed_window[1]``) - decision D-DI2-6.  Repro V31 (from the recheck5.md text) plus the round-5 audit of every other user of a
"newest claim" time: the SUGGESTIONS_DISAGREE sides (V33 media, V34 power draw) had the same fault; the other users are pinned as
controls.  Written by GUPPI Lead's builder from recheck5.md and the repo only; no Bedrock probe file was used.  Synthetic only."""
from __future__ import annotations

import types

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.awareness import timeline as tl
from guppi.kernel import Status

TV_T = ("tv_a", "power")
MEDIA_T = ("tv_a", "media_state")
DRAW_T = ("tv_a", "draw_w")
TVP = "binary_sensor.tv_a_power"
PLUG = "binary_sensor.plug_b_load"
PW = "sensor.plug_b_power"
CAST = "media_player.tv_a"
T8, T12 = "2026-11-01T20:00:08Z", "2026-11-01T20:00:12Z"


def _texts(lines):
    return [(x.kind, x.template, x.text) for x in lines]


def _v31(tmp_path, *, assumed_at=12, assumed=True, single=False):
    """V31: measured plug load "off" and Cast "playing" at t+8, then the hub's #assumed TV power "off" at t+12; is_on at t+20."""
    first = [h.st(PLUG, "off", h.at(8)), h.st(CAST, "playing", h.at(8))]
    tv = [h.st(TVP, "off", h.at(assumed_at), assumed=True)] if assumed else []
    man = h.manifest_with_assumed("sim." + TVP) if assumed else None
    if single:
        return h.scene(tmp_path, [(h.at(14), h.snap(first + tv))], man=man)
    if assumed_at < 8:
        return h.scene(tmp_path, [(h.at(6), h.snap(tv)), (h.at(10), h.snap(first + tv, sid="s2"))], man=man)
    return h.scene(tmp_path, [(h.at(10), h.snap(first)), (h.at(14), h.snap(first + tv, sid="s2"))], man=man)


def _suggestions(tmp_path, who):
    """V33 (who=Cast) / V34 (who=power draw): measured 1.5 W draw and Cast "playing" at t+8 (the two suggestions disagree), then the
    hub's #assumed copy of ``who`` agreeing at t+12."""
    first = [h.st(PW, "1.5", h.at(8)), h.st(CAST, "playing", h.at(8))]
    second = [h.st(PW, "1.5", h.at(12), assumed=True) if who == PW else h.st(PW, "1.5", h.at(8)),
              h.st(CAST, "playing", h.at(12), assumed=True) if who == CAST else h.st(CAST, "playing", h.at(8))]
    return h.scene(tmp_path, [(h.at(10), h.snap(first)), (h.at(14), h.snap(second, sid="s2"))],
                   man=h.manifest_with_assumed("sim." + who))


def _sides(sc, kind):
    return [c for c in hh.conflicts(sc, h.layout(), now=h.at(20)) if c.kind == kind]


def _side_point_lines(ans):
    return [x for x in ans.lines if x.template.startswith("HH_SIDE_POINT")]


# --------------------------------------------------------------------------- R5-B1: V31 (READING_VS_SUGGESTION side)

def test_r5b1_v31_reading_side_is_dated_by_the_measured_report_not_the_newer_assumption(tmp_path):
    sc = _v31(tmp_path)
    p = hh.point(sc, TV_T, h.at(20))
    assert p.status is Status.KNOWN and p.observed_window[1] == h.at(12)          # the newest claim of either kind is the assumption
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    assert _texts(_side_point_lines(ans)) == [
        ("OBSERVED", "HH_SIDE_POINT", f'Observed: "TV A" power reported "off" (12 s ago, {T8}).')]
    (c,) = _sides(sc, "READING_VS_SUGGESTION")
    (side,) = c.observed
    assert (side.target, side.status, side.value, side.observed_at, side.basis) == (TV_T, Status.KNOWN, "off", h.at(8), "MEASURED")
    obs = [x for x in ans.lines if x.subject == TV_T and x.template.startswith("HH_M1_")]          # D-DI2-5 lines unchanged
    assert _texts(obs) == [
        ("OBSERVED", "HH_M1_OBS_MEASURED", f'"TV A" power reported "off" (12 s ago, {T8}); measured sources counted: 1.'),
        ("ESTIMATED", "HH_M1_OBS_ASSUMED", f'"TV A" power: the hub\'s assumption "off" (8 s ago, {T12}) agrees; it was not measured and '
                                           'is not counted as a source.')]
    assert [x.template for x in ans.lines if x.template.startswith("HH_CONF")] == ["HH_CONF_READING"]


def test_r5b1_v31_one_snapshot_variant_gives_the_same_measured_time(tmp_path):
    ans = answers.is_on(_v31(tmp_path, single=True), h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    assert _texts(_side_point_lines(ans)) == [
        ("OBSERVED", "HH_SIDE_POINT", f'Observed: "TV A" power reported "off" (12 s ago, {T8}).')]


def test_r5b1_v31_controls_measured_only_and_an_older_assumption_keep_the_measured_time(tmp_path):
    for sc in (_v31(tmp_path / "c", assumed=False), _v31(tmp_path / "o", assumed_at=4)):
        ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
        oracle.is_on_ok(ans)
        assert _texts(_side_point_lines(ans)) == [
            ("OBSERVED", "HH_SIDE_POINT", f'Observed: "TV A" power reported "off" (12 s ago, {T8}).')]


def test_r5b1_v31_estimated_side_keeps_the_assumptions_own_time_and_says_assumed(tmp_path):
    """Audit control: an ESTIMATED side (every supporting claim is a hub assumption, kernel rule 6) is dated by the assumption and is
    the ESTIMATED 'Assumed, not measured' line - an assumption's time shown as an assumption's time."""
    man = h.manifest_with_assumed("sim." + TVP)
    sc = h.scene(tmp_path, [(h.at(14), h.snap([h.st(CAST, "playing", h.at(8)), h.st(TVP, "off", h.at(12), assumed=True)]))], man=man)
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    assert _texts(_side_point_lines(ans)) == [
        ("ESTIMATED", "HH_SIDE_POINT_ASSUMED", f'Assumed, not measured: the hub assumes "off" for "TV A" power (8 s ago, {T12}).')]


# --------------------------------------------------------------------------- audit: SUGGESTIONS_DISAGREE sides (same function)

def test_r5b1_v33_suggestion_conflict_media_side_is_dated_by_the_measured_report(tmp_path):
    sc = _suggestions(tmp_path, CAST)
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    assert _texts(_side_point_lines(ans)) == [
        ("OBSERVED", "HH_SIDE_POINT", f'Observed: "TV A" power draw reported "1.5" (12 s ago, {T8}).'),
        ("OBSERVED", "HH_SIDE_POINT", f'Observed: "TV A" media state reported "playing" (12 s ago, {T8}).')]
    (c,) = _sides(sc, "SUGGESTIONS_DISAGREE")
    assert [(s.target, s.observed_at, s.basis) for s in c.observed] == [(DRAW_T, h.at(8), "MEASURED"), (MEDIA_T, h.at(8), "MEASURED")]


def test_r5b1_v34_suggestion_conflict_draw_side_is_dated_by_the_measured_report(tmp_path):
    sc = _suggestions(tmp_path, PW)
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    assert _texts(_side_point_lines(ans)) == [
        ("OBSERVED", "HH_SIDE_POINT", f'Observed: "TV A" power draw reported "1.5" (12 s ago, {T8}).'),
        ("OBSERVED", "HH_SIDE_POINT", f'Observed: "TV A" media state reported "playing" (12 s ago, {T8}).')]
    (c,) = _sides(sc, "SUGGESTIONS_DISAGREE")
    assert [(s.target, s.observed_at, s.basis) for s in c.observed] == [(DRAW_T, h.at(8), "MEASURED"), (MEDIA_T, h.at(8), "MEASURED")]
    # audit row: M1 OBS_REPORTED with an agreeing assumption is reachable here and is already replaced (D-DI2-5)
    draw = [x for x in ans.lines if x.subject == DRAW_T and (x.template.startswith("OBS_") or x.template.startswith("HH_M1_"))]
    assert _texts(draw) == [
        ("OBSERVED", "HH_M1_OBS_MEASURED", f'"TV A" power draw reported "1.5" (12 s ago, {T8}); measured sources counted: 1.'),
        ("ESTIMATED", "HH_M1_OBS_ASSUMED", f'"TV A" power draw: the hub\'s assumption "1.5" (8 s ago, {T12}) agrees; it was not measured '
                                           'and is not counted as a source.')]


# --------------------------------------------------------------------------- property: no OBSERVED line carries an assumption's time

def _measured_times(sc, target, now):
    """The times of every measured observation of ``target`` the kernel considered (any placement)."""
    p = hh.point(sc, target, now)
    return {d.observed_at.strftime("%Y-%m-%dT%H:%M:%SZ") for d in tl.observation_details(sc.kernel, p)
            if hh._basis(d) == "MEASURED" and d.observed_at is not None}


def test_r5b1_property_every_observed_line_with_a_time_shows_a_measured_observations_time(tmp_path):
    """Every OBSERVED line in these mixed scenes (DI-2's and M1's) that has a time slot shows the time of a measured observation of its
    subject: an assumption's time is never given as an observation time (principle 1)."""
    scenes = [_v31(tmp_path / "v31"), _v31(tmp_path / "v31s", single=True), _v31(tmp_path / "v31o", assumed_at=4),
              _v31(tmp_path / "v31c", assumed=False), _suggestions(tmp_path / "v33", CAST), _suggestions(tmp_path / "v34", PW)]
    seen = 0
    for sc in scenes:
        ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
        for x in (ans.short, *ans.lines, *ans.explanation.lines):
            slots = dict(x.slots)
            if x.kind == "OBSERVED" and "time" in slots and x.subject is not None:
                assert slots["time"] in _measured_times(sc, x.subject, h.at(20)), x
                seen += 1
    assert seen >= 20


# --------------------------------------------------------------------------- unit: the side rule (fails closed)

def _d(oid, basis, at, placement="supporting"):
    return types.SimpleNamespace(obs_id=oid, basis=basis, observed_at=at, placement=placement, value="off")


def _p(status, window):
    return types.SimpleNamespace(status=status, estimate="off", observed_window=window, last_observed=None)


def test_r5b1_side_rule_dates_a_known_side_by_its_newest_measured_supporting_observation():
    p = _p(Status.KNOWN, (h.at(3), h.at(12)))
    two = (_d(1, "measured", h.at(3)), _d(2, "measured", h.at(8)), _d(3, "estimated", h.at(12)), _d(4, "measured", h.at(30), "excluded"))
    s = hh._side_of_point(p, TV_T, two)
    assert (s.observed_at, s.basis, s.value) == (h.at(8), "MEASURED", "off")
    s = hh._side_of_point(p, TV_T, two[::-1])
    assert s.observed_at == h.at(8)
    s = hh._side_of_point(p, TV_T, (_d(1, "measured", None), _d(2, "estimated", h.at(12))))     # measured time unknown: never the assumption's
    assert (s.observed_at, s.basis) == (None, "MEASURED")
    s = hh._side_of_point(p, TV_T, (_d(1, "measured", h.at(8)),))                               # measured only: the kernel's window as before
    assert (s.observed_at, s.basis) == (h.at(12), "MEASURED")
    s = hh._side_of_point(p, TV_T, (_d(2, "estimated", h.at(12)), _d(3, None, h.at(9))))        # no measured support: fails closed
    assert s.basis == "ASSUMED" and s.observed_at == h.at(12)
