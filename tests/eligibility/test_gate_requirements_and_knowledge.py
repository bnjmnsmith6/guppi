"""B-F2-5: a required assessment that is missing, stale, invalid, ambiguous or UNEVALUABLE is never a pass, and evidence from
different states of knowledge is never combined.

``gate`` evaluates the plan itself, at the projection's horizon.  ``decide`` is the pure core and takes assessments from its
caller, so the rejections are tested on it: each must deny, and none may be combined with current evidence.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from fractions import Fraction

import pytest

import bf25_support as B
import exp02_support as E
from guppi.eligibility import AssessmentPlan, Denial, PlanEntry, decide, gate
from guppi.expectations import ContextValue, Outcome, Why, evaluate, observation_key
from guppi.expectations.evidence import input_ref, observations


def codes(e):
    return sorted(c.value for c in e.codes)


def inputs(k, resource, prop, *, now, upto=None, plan=B.PLAN, evaluated_at=E.EVALUATED_AT):
    """What ``gate`` would hand ``decide``: the projection, its evidence, and the plan's assessments, all at one horizon."""
    upto = k.last_seq if upto is None else upto
    projection = k.project(resource, prop, now=now, upto_seq=upto)
    evidence = {r.obs_id: r for r in observations(k, resource, prop, now=now, upto_seq=upto)}
    assessments = [a for e in plan.entries if e.resource_id == resource and prop in e.reads
                   for a in evaluate(k, e.expectation, resource_id=resource, now=evaluated_at, context=dict(e.context), upto_seq=upto)]
    return projection, evidence, assessments


def covering(assessments, evidence, projection):
    keys = {tuple(observation_key(evidence[i])) for i in projection.supporting}
    return [a for a in assessments if any(tuple(observation_key(i)) in keys for i in a.inputs)]


# ------------------------------------------------------------------ requirements, through the gate

def test_B_F2_5_consistent_coverage_satisfies_a_requirement(documented):
    k = documented[0].kernel
    e = gate(k, E.D1, B.VOLTAGE, now=B.received(17), plan=B.PLAN)
    assert e.eligible and e.findings == ()
    assert [a["outcome"] for a in e.assessments] == ["consistent"] and e.assessments[0]["expectation_id"] == B.PCT.expectation_id


def test_B_F2_5_a_reading_no_required_assessment_covers_is_missing_not_a_pass():
    """After the operator's split (no contradiction is current), a frame that carries voltage and current but no power: the law
    the plan requires cannot cover them."""
    world, _, _, _ = B.split_world()
    at = E.S.RECEIVED[35] + timedelta(minutes=50)
    E.deliver(world, [E.r_frame([(1, [("RS", "2"), ("IC", "910"), ("VL", "2391"), ("TD", "180"), ("TS", "90")])], at, sq=70)])
    for prop in (B.VOLTAGE, B.CURRENT):
        e = gate(world.kernel, E.D1, prop, now=at + timedelta(seconds=1), plan=B.PLAN)
        assert e.kernel_actionable and codes(e) == ["required_assessment_missing"], (prop, codes(e))
        assert e.assessments == ()
    assert gate(world.kernel, E.D1, B.VOLTAGE, now=at + timedelta(seconds=1), plan=B.cw3_plan(required=frozenset())).eligible


@pytest.mark.parametrize("nameplate, why", [(None, "context_missing"), (Fraction(3000), "context_invalid")])
def test_B_F2_5_a_misdeclared_plan_is_unevaluable_never_a_pass(documented, nameplate, why):
    """With the nameplate omitted, or outside the declared range, every % assessment is UNEVALUABLE: no contradiction is found,
    and the frame-32 voltage is still denied, as unevaluable."""
    k = documented[0].kernel
    context = {} if nameplate is None else {E.D1: {"nameplate_w": ContextValue(nameplate, "W", "a wrong declaration (test)")}}
    e = gate(k, E.D1, B.VOLTAGE, now=B.received(32), plan=B.cw3_plan(context=context))
    assert e.kernel_actionable and codes(e) == ["required_assessment_unevaluable"]
    assert {f.detail for f in e.findings} == {why}


def test_B_F2_5_what_is_required_is_the_plans_to_say(documented):
    """Without requirements only the contradiction denies the frame-35 voltage; with them its unevaluable sample denies too."""
    k = documented[0].kernel
    assert codes(gate(k, E.D1, B.VOLTAGE, now=B.received(35), plan=B.cw3_plan(required=frozenset()))) == ["contradicted"]
    assert codes(gate(k, E.D1, B.VOLTAGE, now=B.received(35), plan=B.PLAN)) == ["contradicted", "required_assessment_unevaluable"]


def test_B_F2_5_the_plan_is_explicit_versioned_and_checked():
    with pytest.raises(ValueError):
        PlanEntry(B.W, E.D1, {}, frozenset({"discharge_line_temp_c"}))           # the law does not read it
    with pytest.raises(ValueError):
        PlanEntry(B.W, E.D1, {"nameplate_w": E.CONTEXT[E.D1]["nameplate_w"]}, frozenset())   # not a parameter of this binding
    with pytest.raises(ValueError):
        PlanEntry(B.PCT, E.D1, {"nameplate_w": 2500}, frozenset())               # not a ContextValue
    with pytest.raises(ValueError):
        PlanEntry(B.PCT, E.D1, {}, {B.POWER_PCT})                                # not a frozenset
    entry = PlanEntry(B.W, E.D1, {}, frozenset())
    for bad in (dict(plan_id="", version=1, entries=()), dict(plan_id="p", version=0, entries=()),
                dict(plan_id="p", version=True, entries=()), dict(plan_id="p", version=1, entries=(entry, entry)),
                dict(plan_id="p", version=1, entries=(entry, PlanEntry(replace(B.W, statement="another declaration"), E.D2, {}, frozenset())))):
        with pytest.raises(ValueError):
            AssessmentPlan(**bad)
    assert B.cw3_plan().digest == B.PLAN.digest != B.cw3_plan(version=2).digest != B.cw3_plan(required=frozenset()).digest
    assert B.PLAN.entry(B.PCT.expectation_id, E.D1) is not None and B.PLAN.entry(B.PCT.expectation_id, "elsewhere") is None


# ------------------------------------------------------------------ the pure core: what it is handed is checked, never trusted

def test_B_F2_5_decide_is_what_gate_does(documented):
    k = documented[0].kernel
    for n, prop in ((17, B.VOLTAGE), (32, B.VOLTAGE), (35, B.CURRENT), (32, B.POWER_PCT)):
        assert decide(*inputs(k, E.D1, prop, now=B.received(n)), B.PLAN).decision_id == \
            gate(k, E.D1, prop, now=B.received(n), plan=B.PLAN).decision_id


def test_B_F2_5_assessments_from_another_horizon_are_rejected_not_combined(documented):
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(17))
    _, _, stale = inputs(k, E.D1, B.VOLTAGE, now=B.received(17), upto=k.last_seq - 1)
    assert decide(projection, evidence, current, B.PLAN).eligible
    for supplied in (stale, current + stale):
        e = decide(projection, evidence, supplied, B.PLAN)
        assert not e.eligible and Denial.KNOWLEDGE_MISMATCH in e.codes
        assert {a["upto_seq"] for a in e.assessments if a["id"] in {f.assessment for f in e.findings if f.code is Denial.KNOWLEDGE_MISMATCH}} \
            == {k.last_seq - 1}
    assert codes(decide(projection, evidence, stale, B.PLAN)) == ["knowledge_mismatch", "required_assessment_missing"]


def test_B_F2_5_assessments_of_another_version_or_context_are_rejected(documented):
    k = documented[0].kernel
    now = B.received(17)
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=now)
    newer = replace(B.PCT, version=2)
    other_version = list(evaluate(k, newer, resource_id=E.D1, now=E.EVALUATED_AT, context=E.CONTEXT[E.D1]))
    other_context = list(evaluate(k, B.PCT, resource_id=E.D1, now=E.EVALUATED_AT,
                                  context={"nameplate_w": ContextValue(2400, "W", "another declaration (test)")}))
    for supplied in (current + other_version, current + other_context):
        e = decide(projection, evidence, supplied, B.PLAN)
        assert not e.eligible and Denial.PLAN_MISMATCH in e.codes
    stale_plan = B.cw3_plan(version=2)
    stale_plan = AssessmentPlan(stale_plan.plan_id, 2, tuple(replace(x, expectation=newer) if x.expectation is B.PCT else x
                                                            for x in stale_plan.entries))
    e = decide(projection, evidence, current, stale_plan)                     # the plan moved on; these assessments did not
    assert not e.eligible and Denial.PLAN_MISMATCH in e.codes and e.plan[:2] == ("exp02.cw3.power_law", 2)


def test_B_F2_5_an_assessment_whose_record_does_not_follow_from_its_inputs_is_invalid(documented):
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(32))
    (a,) = [a for a in covering(current, evidence, projection) if a.outcome is Outcome.CONTRADICTED]
    v = next(i for i in a.inputs if i.name == "V")
    forged = [
        replace(a, outcome=Outcome.CONSISTENT),                                   # the outcome does not follow from the margin
        replace(a, outcome=Outcome.CONSISTENT, margin=-a.margin),                  # nor do the numbers from the inputs
        replace(a, evaluated_at=a.subject.received_at - timedelta(seconds=1)),     # evaluated before its evidence arrived
        replace(a, tolerance=a.tolerance * 10),                                    # not the declaration's tolerance
        replace(a, inputs=tuple(replace(i, reported_value=Fraction(1)) if i is v else i for i in a.inputs)),  # not as the kernel says
        replace(a, outcome=Outcome.UNEVALUABLE),                                   # UNEVALUABLE with numbers and no reason
        replace(a, lhs=a.lhs + 1, margin=a.margin - 1),                            # numbers that do not follow from the inputs
    ]
    for f in forged:
        others = [x for x in current if x is not a]
        e = decide(projection, evidence, others + [f], B.PLAN)
        assert not e.eligible and Denial.ASSESSMENT_INVALID in e.codes, f


def test_B_F2_5_two_different_assessments_of_one_subject_are_ambiguous(documented):
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(17))
    (a,) = covering(current, evidence, projection)
    other = replace(a, outcome=Outcome.UNEVALUABLE, inputs=(a.subject,), lhs=None, rhs=None, margin=None, not_distinguished=(),
                    unevaluable=(("V", Why.INPUT_MISSING, "a second reading of the same sample (test)"),))
    e = decide(projection, evidence, current + [other], B.PLAN)
    assert not e.eligible and Denial.ASSESSMENT_AMBIGUOUS in e.codes
    assert decide(projection, evidence, current + current, B.PLAN).decision_id == decide(projection, evidence, current, B.PLAN).decision_id


def test_B_F2_5_evidence_must_be_the_projections_own(documented):
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(17))
    with pytest.raises(ValueError):
        decide(projection, {}, current, B.PLAN)
    wrong_ordinals = {i: input_ref(k.explain(i)) for i in evidence}               # identities without their ordinals
    assert any(observation_key(wrong_ordinals[i]) != observation_key(evidence[i]) for i in projection.supporting)
    with pytest.raises(ValueError):
        decide(projection, wrong_ordinals, current, B.PLAN)


def test_B_F2_5_assessments_about_another_resource_never_deny_even_when_stale_or_forged(documented):
    """Isolation holds for rejections too: what is wrong with an assessment of 2E90B4 is no reason to deny an answer about 7C41D9."""
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(17))
    _, _, d2_stale = inputs(k, E.D2, B.VOLTAGE, now=B.received(17), upto=k.last_seq - 1)
    _, _, d2_current = inputs(k, E.D2, B.VOLTAGE, now=B.received(17))
    d2_forged = [replace(a, tolerance=a.tolerance + 1) for a in d2_current]
    base = decide(projection, evidence, current, B.PLAN)
    assert base.eligible
    assert decide(projection, evidence, current + d2_stale + d2_forged, B.PLAN).decision_id == base.decision_id


def test_B_F2_5_at_one_horizon_an_assessments_content_does_not_depend_on_its_evaluation_time(documented, online):
    """Why "compatible evaluation context" compares the horizon, the declaration and the context, but not the evaluation time:
    at a fixed ``upto_seq`` the same assessments come out (by the gate's reference) whenever they are evaluated."""
    from guppi.eligibility import assessment_ref
    later = E.EVALUATED_AT + timedelta(days=3)
    compared = 0
    for k, horizons in ((documented[0].kernel, (documented[0].kernel.last_seq - 1, documented[0].kernel.last_seq)),
                        (online[0].kernel, (online[2][17], online[2][32], online[2][35]))):
        for upto in horizons:
            for resource in (E.D1, E.D2):
                for x in (B.PCT, B.W):
                    context = E.CONTEXT.get(resource) if x is B.PCT else None
                    first = [assessment_ref(a) for a in evaluate(k, x, resource_id=resource, now=E.EVALUATED_AT, context=context, upto_seq=upto)]
                    again = [assessment_ref(a) for a in evaluate(k, x, resource_id=resource, now=later, context=context, upto_seq=upto)]
                    assert first == again, (upto, resource, x.expectation_id)
                    compared += len(first)
    assert compared > 300
