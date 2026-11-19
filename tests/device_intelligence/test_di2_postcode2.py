"""DI-2 (offline household awareness): tests written AFTER the code (post-code, disclosed in DI-2-RESULTS.md), added because mutation
run 3 (head 3a775ac) left these behaviours unpinned.  They pin reviewed behaviour of the existing code and are not independent of it.
No production code was changed for them.  Synthetic fixtures only; offline."""
from __future__ import annotations

import dataclasses

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers, household
from guppi.awareness import timeline as tl
from guppi.kernel import Status


def _one(tmp_path, states):
    return h.scene(tmp_path, [(h.at(5), h.snap(states, sid="s1"))])


# --------------------------------------------------------------------------- a kernel exclusion is rendered as "not used"

def test_a_report_timed_after_now_is_shown_as_not_used_with_the_kernels_reason(tmp_path):
    sc = _one(tmp_path, h.fresh_all(h.at(25)))                         # every report claims a time 15 s after `now`
    f = household.staleness(sc, now=h.at(10))
    assert f.sources["sim.light.lamp_c"].verdict == "EXCLUDED"
    out = answers.freshness_lines(sc, now=h.at(10))
    oracle.lines_ok(out)
    excl = [x for x in out if x.template == "HH_FRESH_SOURCE_EXCLUDED"]
    assert len(excl) == 7                                               # every reporting source; tv_a_power never reported
    assert all(x.kind == "FRESHNESS" and ": not used: " in x.text for x in excl)
    assert not any(x.template == "HH_FRESH_SOURCE" and "current" in x.text for x in out)


# --------------------------------------------------------------------------- per-source verdict words (renderer only)

def _with_verdict(monkeypatch, sc, verdict):
    real = household.staleness

    def fake(scene, *, now):
        f = real(scene, now=now)
        s = dataclasses.replace(f.sources["sim.light.lamp_c"], verdict=verdict, kernel_verdict=verdict)
        return dataclasses.replace(f, sources={**f.sources, "sim.light.lamp_c": s})
    monkeypatch.setattr(household, "staleness", fake)


def test_freshness_uncertain_and_superseded_have_their_own_words(tmp_path, monkeypatch):
    sc = _one(tmp_path, h.fresh_all(h.at(0)))
    for verdict, word in (("FRESHNESS_UNCERTAIN", "freshness uncertain"), ("SUPERSEDED", "replaced by a newer report")):
        _with_verdict(monkeypatch, sc, verdict)
        out = answers.freshness_lines(sc, now=h.at(10))
        oracle.lines_ok(out)
        mine = [x for x in out if x.subject == ("lamp_c", "power") and x.template == "HH_FRESH_SOURCE"]
        assert len(mine) == 1 and mine[0].text.startswith(f'"light.lamp_c": {word} (last report '), (verdict, mine)
        monkeypatch.undo()


# --------------------------------------------------------------------------- change kinds (renderer only)

def test_became_unknown_and_became_invalid_have_their_own_lines_and_never_say_off(tmp_path, monkeypatch):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")), (h.at(35), h.snap(h.fresh_all(h.at(30)), sid="s2"))])
    step = sc.steps[1].index
    real = tl.timeline

    def fake(kernel, steps, targets, roots):
        t = real(kernel, steps, targets, roots)
        extra = (tl.Change(step, ("lamp_c", "power"), "BECAME_UNKNOWN", (Status.KNOWN, "on"), (Status.UNKNOWN, None), ()),
                 tl.Change(step, ("tv_a", "media_state"), "BECAME_INVALID", (Status.KNOWN, "playing"), (Status.UNKNOWN, None), ()))
        return dataclasses.replace(t, changes=t.changes + extra)
    monkeypatch.setattr(tl, "timeline", fake)
    a = answers.changes(sc, h.layout(), "living room", since=h.at(10), now=h.at(40))
    oracle.changes_ok(a)
    tids = [x.template for x in a.lines]
    assert "HH_CHG_UNKNOWN" in tids and "HH_CHG_INVALID" in tids
    unknown = next(x for x in a.lines if x.template == "HH_CHG_UNKNOWN")
    assert unknown.kind == "UNKNOWN" and "not the same as off" in unknown.text
    assert tids[tids.index("HH_CHG_INVALID") + 1] == "HH_NOTE_MEDIA"
    assert a.short.template == "HH_ROOM_HEAD"


def test_a_real_unreadable_report_is_a_became_invalid_change(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")),
                            (h.at(35), h.snap(h.fresh_all(h.at(30), media="unavailable", lamp_c="unavailable"), sid="s2"))])
    a = answers.changes(sc, h.layout(), "living room", since=h.at(10), now=h.at(40))
    oracle.changes_ok(a)
    assert [x.template for x in a.lines] == ["HH_CHG_INVALID", "HH_CHG_INVALID", "HH_NOTE_MEDIA", "HH_ROOM_CAVEAT"]


# --------------------------------------------------------------------------- a reading against suggestions: only the disagreeing ones

def test_reading_vs_suggestion_lists_only_the_suggestions_that_disagree_with_the_reading(tmp_path):
    sc = _one(tmp_path, h.fresh_all(h.at(0), media="playing", draw="0", load="off"))
    rvs = [c for c in household.conflicts(sc, h.layout(), now=h.at(10)) if c.kind == "READING_VS_SUGGESTION"]
    assert rvs
    for c in rvs:
        side = c.observed[0]
        assert side.value is not None
        assert c.inferred and all(i.proposition != side.value for i in c.inferred), c


# --------------------------------------------------------------------------- the short answer: a conflict even without a conflict list

def test_the_short_answer_is_a_conflict_whenever_m1_reports_a_dispute_or_crosscheck(tmp_path):
    cases = {"DISPUTED": h.fresh_all(h.at(0), media=None, draw=None, tv_power="on", load="off"),
             "CROSSCHECK": h.fresh_all(h.at(0), media="playing", draw="0", load=None)}
    for name, states in cases.items():
        sc = _one(tmp_path / name, states)
        expl = answers.m1_explain(sc, "tv_a", now=h.at(10), prop="power")
        tids = {x.template for x in expl.lines}
        assert name in tids, (name, tids)
        short = answers._short(sc, "tv_a", expl, (), h.at(10))          # no DI-2 conflict list passed in
        assert short.template == "HH_SHORT_CONFLICT", name
