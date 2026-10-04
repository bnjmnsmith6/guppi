"""B-F2-3: the two-sided relation, discrimination, residuals, Standing and the plan (specification sections 5, 6, 7 and 11;
T-1, D-0 to D-2, C-1 to C-4)."""
from __future__ import annotations

from datetime import timedelta
from fractions import Fraction as F

import pytest

import bf23_support as B
import bf23_world as W
from bf23_sim import Segment
from guppi.corroboration import EvaluationContext, SubjectRef, parameters as P, standing_at
from guppi.expectations import Outcome, Standing

LATER = timedelta(minutes=10)


def _query(s):
    instant = s.inst.sample_instants(s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=3))[0]
    return instant, W.next_minute(instant)


def _run(**kw):
    s = W.scenario(**kw)
    instant, t_r = _query(s)
    W.extend(s, 30)
    return s, instant


# --------------------------------------------------------------------------- the relation (T-1) and a disagreement

def test_an_evidenced_meter_that_disagrees_contradicts_both_and_names_no_winner():
    s, instant = _run(gains={"cw3.ct": 1.008, "cw3.vt": 0.998, "rm.ct": 0.90, "rm.vt": 0.999})
    result, a = W.ask(s, instant)
    assert (a.outcome, a.level, a.codes, a.corroborates) == (Outcome.CONTRADICTED, "evidenced", (), False)
    assert abs(a.lhs - a.rhs) > a.tolerance and a.margin < 0
    assert result.standing is Standing.CONTRADICTED
    assert len(a.implicates()) == 2 and "a meter error, or a changed meter meaning" in a.not_distinguished


def test_a_wrong_nameplate_by_25_percent_is_contradicted():
    s, instant = _run(nameplate_device=2500, nameplate_plan=2000)
    result, a = W.ask(s, instant)
    assert a.outcome is Outcome.CONTRADICTED and result.standing is Standing.CONTRADICTED


def test_a_nameplate_within_s_min_is_not_discriminating_and_the_device_claim_differs():
    s, instant = _run(nameplate_device=2500, nameplate_plan=2400)
    result, a = W.ask(s, instant)
    assert a.outcome is Outcome.CONSISTENT and not a.corroborates
    assert set(a.codes) == {"not_discriminating", "residual_occurred:nameplate_claim_differs"}
    assert ("alt:25 W per count", "not_discriminating") in a.discrimination
    assert result.standing is Standing.UNCORROBORATED


def test_an_idle_sample_is_not_discriminating():
    def schedule(end):
        step_at = W.T0 + 4 * (3 * B.PERIOD + B.GAP) + B.PERIOD
        return [Segment(B.T_TRAFFIC - timedelta(hours=1), step_at, "running", 1850.0),
                Segment(step_at, step_at + timedelta(minutes=15), "running", 2450.0),
                Segment(step_at + timedelta(minutes=15), W.END + timedelta(minutes=5), "running", 1850.0),
                Segment(W.END + timedelta(minutes=5), W.END + timedelta(days=5), "idle", 40.0)]
    s = W.scenario(schedule=schedule(W.END))
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    assert a.outcome is Outcome.CONSISTENT and "not_discriminating" in a.codes and not a.corroborates


# --------------------------------------------------------------------------- discrimination arithmetic (D-1)

def _decide(lhs, R, q):
    """D-1 exactly as registered: both endpoints contradicted, each at its own quantum."""
    return all(abs(k * lhs - R) > P.tolerance(R, max(q, k * q)) for k in (1 - P.S_MIN, 1 + P.S_MIN))


def test_each_rescaling_is_tested_at_its_own_quantum():
    """The pre-registration check's counterexample: plan NP 2272 W (q = 22.72 W), count 40, R = 951 W."""
    q, lhs, R = F(2272, 100), 40 * F(2272, 100), F(951)
    assert abs(lhs - R) <= P.tolerance(R, q)
    assert abs(F(11, 10) * lhs - R) > P.tolerance(R, q)                 # contradicted at the pair's T ...
    assert not _decide(lhs, R, q)                                        # ... but not at its own: not discriminating


def test_the_alternative_classification_drives_not_discriminating(monkeypatch):
    s, instant = _run()
    _, a = W.ask(s, instant)
    labels = dict(a.discrimination)
    assert labels["alt:25 W per count"] == "equivalent_here" and labels["alt:1 W per count"] == "excluded_by_s_min"
    assert labels["k=9/10"] == labels["k=11/10"] == "contradicted"


# --------------------------------------------------------------------------- Standing (C-3) and the plan (C-4)

def test_only_the_subject_is_corroborated_never_the_reference():
    from guppi.expectations import observation_key
    s, instant = _run()
    result, a = W.ask(s, instant)
    assert a.corroborates and observation_key(result.subject) == observation_key(a.subject)
    assert observation_key(a.reference) != observation_key(a.subject)


def test_an_inadmissible_reference_changes_no_standing():
    s, instant = _run(declare=False)
    result, a = W.ask(s, instant)
    assert a.outcome is Outcome.UNEVALUABLE and result.standing is Standing.UNCORROBORATED       # from B-F2-1 alone
    assert result.b_f2_1_assessments and all(x.outcome is Outcome.CONSISTENT for x in result.b_f2_1_assessments
                                             if x.subject.observed_at == instant)


def _refusal(s, instant, **kw):
    return W.ask(s, instant, **kw)[0].refused


def test_plan_refusals():
    s, instant = _run()
    ctx = s.world.context
    assert _refusal(s, instant, plan="0" * 64) == "plan_not_registered"
    assert W.ask(s, instant, upto_seq=1)[0].refused == "plan_not_registered"                    # registered later
    fitted = B.plan(s.resource, [s.meter_source], nameplate_w=2300)
    digest = ctx.register_plan(fitted, s.kernel.last_seq)
    assert _refusal(s, instant, plan=digest) == "plan_after_reading"
    assert _refusal(s, instant) == "plan_superseded"                                             # the later one is in force
    assert _refusal(s, instant, reference_source="rm1-somewhere") in ("plan_superseded", "reference_not_in_plan")
    assert _refusal(s, instant, now=s.delivered_to - timedelta(hours=1)) in ("plan_superseded", "now_before_horizon")


def test_a_plan_registered_after_any_meter_reading_on_the_resource_is_refused():
    s, instant = _run()
    other = B.plan(s.resource, ["rm1-new-source"])
    s2 = W.scenario()
    digest = s2.world.context.register_plan(other, s2.kernel.last_seq)
    assert W.ask(s2, instant, plan=digest)[0].refused == "plan_after_reading"


def test_plan_invalid_and_reference_not_in_plan_and_now_before_horizon():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    ctx = EvaluationContext(plans={}, declarations=s.context().declarations, cases=s.context().cases, adapters=B.adapters())
    bad = dict(s.plan, parameters="0" * 64)
    ctx.plans = {B.canonical_sha256(bad): (bad, 0)}
    subject = SubjectRef(B.SUBJECT_SOURCE, s.subject_property, instant)
    r = standing_at(s.kernel, s.resource, subject, now=s.delivered_to + timedelta(hours=1), upto_seq=s.kernel.last_seq,
                    plan=B.canonical_sha256(bad), context=ctx)
    assert r.refused == "plan_invalid"
    np_ = dict(s.plan, nameplate=dict(s.plan["nameplate"], value="3000"))
    ctx.plans = {B.canonical_sha256(np_): (np_, 0)}
    assert standing_at(s.kernel, s.resource, subject, now=s.delivered_to + timedelta(hours=1), upto_seq=s.kernel.last_seq,
                       plan=B.canonical_sha256(np_), context=ctx).refused == "plan_invalid"
    assert W.ask(s, instant, reference_source="rm1-elsewhere")[0].refused == "reference_not_in_plan"
    assert W.ask(s, instant, now=s.delivered_to - timedelta(minutes=5))[0].refused == "now_before_horizon"
    assert W.ask(s, instant)[0].refused is None


@pytest.mark.parametrize("nameplate", ["999", "2501"])
def test_the_plan_nameplate_range(nameplate):
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    changed = dict(s.plan, nameplate=dict(s.plan["nameplate"], value=nameplate))
    plans = {B.canonical_sha256(changed): (changed, 0)}
    ctx = EvaluationContext(plans=plans, declarations=s.context().declarations, cases=s.context().cases, adapters=B.adapters())
    r = standing_at(s.kernel, s.resource, SubjectRef(B.SUBJECT_SOURCE, s.subject_property, instant),
                    now=s.delivered_to + timedelta(hours=1), upto_seq=s.kernel.last_seq, plan=B.canonical_sha256(changed), context=ctx)
    assert r.refused == "plan_invalid"


def test_a_contradiction_learned_at_a_later_horizon_leaves_the_earlier_assessment_unchanged():
    s = W.scenario(gains={"cw3.ct": 1.008, "cw3.vt": 0.998, "rm.ct": 0.90, "rm.vt": 0.999})
    instant, t_r = _query(s)
    W.extend(s, 30)
    early_seq = max(e["seq"] for e in s.kernel.events("raw") if e["at"] <= t_r + timedelta(seconds=20))
    now = s.delivered_to + timedelta(hours=1)
    early = W.ask(s, instant, upto_seq=early_seq, now=now)[1]
    late = W.ask(s, instant, now=now)[1]
    assert early.outcome is Outcome.UNEVALUABLE and late.outcome is Outcome.CONTRADICTED
    W.extend(s, 10)
    assert W.ask(s, instant, upto_seq=early_seq, now=now)[1].assessment_id == early.assessment_id
