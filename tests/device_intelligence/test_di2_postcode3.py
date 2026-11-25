"""DI-2 (offline household awareness): POST-CODE tests, written after mutation run 9 at ebe2b4d (re-check 3 round, disclosed in
DI-2-RESULTS.md section 10).  They pin, at unit level, the selection logic added by the re-check 3 fix whose mutants survived run 9:
the DISPUTED and INVALID basis rules, the re-sent flag words, which conflict sides carry an assumption, the conflict-head exception
for SUGGESTIONS_DISAGREE, the disputed-point line for a dispute with no listed side, and the one-held-line-per-entity-and-basis rule.
These are not pre-registered cases.  STUBS (disclosed): kernel details, points, sides, conflicts and staleness results are built as
plain objects, and three tests monkeypatch ``timeline.observation_details``, ``household._point_side`` or ``household.staleness``
for the code under test only.  Synthetic only."""
from __future__ import annotations

import types

import di2_world as h
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.kernel import Status

TV = ("tv_a", "power")
NS = types.SimpleNamespace


def _d(placement, basis, reason=None, value="on", at=None):
    return NS(placement=placement, basis=basis, reason=reason, value=value, observed_at=at, source_id="sim.x")


def test_a_disputed_side_counts_supporting_contenders_too():
    """O152: a DISPUTED side is MEASURED only when every supporting AND conflicting contender is measured."""
    p = NS(status=Status.DISPUTED)
    assert hh._side_of_point(p, TV, (_d("supporting", "assumed"), _d("conflicting", "measured", value="off"))).basis == "ASSUMED"
    assert hh._side_of_point(p, TV, (_d("supporting", "measured"), _d("conflicting", "measured", value="off"))).basis == "MEASURED"
    assert hh._side_of_point(p, TV, (_d("supporting", "measured"), _d("excluded", "assumed"))).basis == "MEASURED"
    assert hh._side_of_point(p, TV, ()).basis == "ASSUMED"


def test_an_invalid_point_takes_the_basis_of_its_excluded_invalid_observations(monkeypatch):
    """O164, O165, O168, O171: spec 4.4 "Basis of a change" for INVALID."""
    R = hh.Reason
    cases = [((_d("excluded", "measured", R.INVALID),), "MEASURED"),
             ((_d("excluded", "measured", R.LATEST_INVALID),), "MEASURED"),
             ((_d("excluded", "measured", R.INVALID), _d("excluded", "assumed", R.SUPERSEDED)), "MEASURED"),   # other reasons: not behind it
             ((_d("excluded", "measured", R.INVALID), _d("supporting", "assumed", R.INVALID)), "MEASURED"),    # only excluded ones
             ((_d("excluded", "measured", R.INVALID), _d("excluded", "assumed", R.LATEST_INVALID)), "ASSUMED"),
             ((_d("excluded", "assumed", R.INVALID),), "ASSUMED"),
             ((), "ASSUMED")]
    for details, want in cases:
        monkeypatch.setattr(hh.tl, "observation_details", lambda kernel, p, _d=details: _d)
        assert hh.point_basis(NS(kernel=None), NS(status=Status.INVALID), TV) == want, details


def test_a_re_sent_entry_through_both_routes_names_neither_basis():
    """O254, O258: "re-sent a report" only when every route used was measured; the hub's assumed state only when every one was assumed."""
    scene = NS(routes={("light.x", False): NS(source_id="m"), ("light.x", True): NS(source_id="a")})
    step = lambda *sids: NS(ingested=tuple(("light.x", s, None) for s in sids))                  # noqa: E731
    k = "REPORT_REPEATED_UNCHANGED"
    assert answers._flag(scene, step("m"), "light.x", k) == "re-sent a report with an unchanged time"
    assert answers._flag(scene, step("a"), "light.x", k) == "re-sent the hub's assumed state with an unchanged time"
    assert answers._flag(scene, step("m", "a"), "light.x", k) == "re-sent its state with an unchanged time"
    assert answers._flag(scene, step(), "light.x", k) == "re-sent its state with an unchanged time"
    assert answers._flag(scene, None, "light.x", k) == "re-sent its state with an unchanged time"
    assert answers._flag(scene, step("m"), "light.x", "GAP") == "was missing from the latest snapshot"


def test_which_conflict_sides_carry_an_assumption():
    """O264, O268: a side carries an assumption when it is not MEASURED and shows something (a report, a value, or a dispute)."""
    side = lambda eid, status, value, basis: hh.ObservedSide(TV, eid, None, status, value, None, basis)   # noqa: E731
    assert answers._carries_assumption(side("x", None, None, "ASSUMED"))               # an unreadable assumed report
    assert answers._carries_assumption(side("x", None, "on", "ASSUMED"))
    assert answers._carries_assumption(side(None, Status.ESTIMATED, "on", "ASSUMED"))
    assert answers._carries_assumption(side(None, Status.DISPUTED, None, "ASSUMED"))
    assert not answers._carries_assumption(side(None, Status.UNKNOWN, None, "ASSUMED"))   # shows nothing
    assert not answers._carries_assumption(side(None, Status.INVALID, None, "ASSUMED"))
    assert not answers._carries_assumption(side("x", None, "on", "MEASURED"))
    assert not answers._carries_assumption(side(None, Status.DISPUTED, None, "MEASURED"))


def _scene(tmp_path):
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st("binary_sensor.tv_a_power", "on", h.at(8))]))])


def test_a_suggestions_conflict_head_has_no_assumed_form(tmp_path):
    """O422: spec 4.3 "Conflict heads": the SUGGESTIONS_DISAGREE head names no report, so it has no _ASSUMED form."""
    sc = _scene(tmp_path)
    c = hh.Conflict("SUGGESTIONS_DISAGREE", TV, (hh.ObservedSide(TV, None, None, Status.ESTIMATED, "on", h.at(8), "ASSUMED"),), ())
    out = answers.conflict_lines(sc, h.layout(), now=h.at(20), found=(c,))
    assert [x.template for x in out] == ["HH_CONF_SUGGESTIONS", "HH_SIDE_POINT_ASSUMED"]


def test_a_dispute_with_no_listed_side_takes_the_point_basis(tmp_path, monkeypatch):
    """O430-O437: a dispute with no observed and no inferred side gets one disputed-point line, by the point's basis.  Unreachable
    from a real scene (a DISPUTED point always has non-excluded contenders), so the point side is stubbed."""
    sc = _scene(tmp_path)
    c = hh.Conflict("SOURCES_DISAGREE", TV, (), ())
    for basis, want in (("MEASURED", ("OBSERVED", "HH_SIDE_POINT_DISPUTED")), ("ASSUMED", ("ESTIMATED", "HH_SIDE_POINT_DISPUTED_ASSUMED"))):
        monkeypatch.setattr(hh, "_point_side", lambda scene, t, now, _b=basis: hh.ObservedSide(t, None, None, Status.DISPUTED, None, None, _b))
        out = answers.conflict_lines(sc, h.layout(), now=h.at(20), found=(c,))
        assert [x.template for x in out] == ["HH_CONF_SOURCES", want[1]]
        assert (out[1].kind, out[1].subject) == (want[0], TV)
        assert '"TV A" power' in out[1].text
    other = hh.Conflict("SOURCES_DISAGREE", TV, (hh.ObservedSide(TV, "x", "sim.x", None, "on", h.at(8), "MEASURED"),), ())
    assert not any(x.template.startswith("HH_SIDE_POINT_DISPUTED")
                   for x in answers.conflict_lines(sc, h.layout(), now=h.at(20), found=(other,)))


def test_one_held_line_per_entity_and_basis(tmp_path, monkeypatch):
    """O362, O364: freshness_lines gives one HH_FRESH_HELD line per (entity, basis), however many set-aside routes hold it."""
    sc = _scene(tmp_path)
    did = next(iter(hh.staleness(sc, now=h.at(20)).devices))
    src = lambda sid, basis: NS(device_id=did, entity_id="light.x", source_id=sid, basis=basis, verdict="SET_ASIDE",  # noqa: E731
                                reason="IDENTITY", kernel_verdict="CURRENT", target=TV, flags=())
    for sources, want in (((src("a", "MEASURED"), src("b", "MEASURED")), ["HH_FRESH_HELD"]),
                          ((src("a", "MEASURED"), src("b", "ASSUMED"), src("c", "ASSUMED")), ["HH_FRESH_HELD", "HH_FRESH_HELD_ASSUMED"])):
        fake = NS(devices={did: NS(verdict="NO_REPORTS")}, sources={s.source_id: s for s in sources}, entities={"light.x": "SET_ASIDE"})
        monkeypatch.setattr(hh, "staleness", lambda scene, now, _f=fake: _f)
        out = answers.freshness_lines(sc, now=h.at(20))
        assert [x.template for x in out if x.template.startswith("HH_FRESH_HELD")] == want
        assert [x.template for x in out if x.template == "HH_FRESH_SOURCE_ASIDE"] == ["HH_FRESH_SOURCE_ASIDE"]
