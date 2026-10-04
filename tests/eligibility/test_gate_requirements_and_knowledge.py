"""B-F2-5: a required assessment that is missing, stale, invalid, ambiguous or UNEVALUABLE is never a pass, and evidence from
different states of knowledge is never combined.

``gate`` evaluates the plan itself, at the projection's horizon.  ``decide`` is the pure core and takes assessments from its
caller, so the rejections are tested on it: each must deny, and none may be combined with current evidence.  (``decide``
cannot see an assessment its caller left out, nor check the values of inputs that are not supporting observations; ``gate``
has neither gap.)
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from fractions import Fraction

import pytest

import bf25_support as B
import exp02_support as E
import guppi.eligibility.core as G
from guppi.eligibility import AssessmentPlan, Denial, PlanEntry, Requirement, assessment_ref, decide, gate
from guppi.expectations import ContextValue, Outcome, Why, evaluate, observation_key
from guppi.expectations.evidence import input_ref, observations


def codes(e):
    return sorted(c.value for c in e.codes)


def inputs(k, resource, prop, *, now, upto=None, plan=B.PLAN, evaluated_at=E.EVALUATED_AT, assess_upto=None):
    """What ``gate`` would hand ``decide``: the projection, its evidence, and the plan's assessments, all at one horizon (or the
    assessments at ``assess_upto``, to test a mismatch)."""
    upto = k.last_seq if upto is None else upto
    projection = k.project(resource, prop, now=now, upto_seq=upto)
    evidence = {r.obs_id: r for r in observations(k, resource, prop, now=now, upto_seq=upto)}
    assessments = [a for e in plan.entries if e.resource_id == resource and prop in e.reads
                   for a in evaluate(k, e.expectation, resource_id=resource, now=evaluated_at, context=dict(e.context),
                                     upto_seq=upto if assess_upto is None else assess_upto)]
    return projection, evidence, assessments


def covering(assessments, evidence, projection):
    keys = {tuple(observation_key(evidence[i])) for i in projection.supporting}
    return [a for a in assessments if any(tuple(observation_key(i)) in keys for i in a.inputs)]


def with_entries(plan, *entries, requirements=()):
    return AssessmentPlan(plan.plan_id, plan.version + 1, plan.entries + entries, plan.requirements + tuple(requirements))


# ------------------------------------------------------------------ requirements, through the gate

def test_B_F2_5_consistent_coverage_satisfies_a_requirement(documented):
    k = documented[0].kernel
    e = gate(k, E.D1, B.VOLTAGE, now=B.received(17), plan=B.PLAN)
    assert e.eligible and e.findings == ()
    assert [a["outcome"] for a in e.assessments] == ["consistent"] and e.assessments[0]["expectation_id"] == B.PCT.expectation_id
    assert {tuple(q["any_of"]) for q in e.requirements} == {tuple(sorted((B.PCT.expectation_id, B.W.expectation_id)))}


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


def test_B_F2_5_each_requirement_must_be_met_on_its_own(documented):
    """Requirements are not pooled: a second required check that does not cover the sample is missing, even though the first
    one covers it; and a requirement naming only the binding the sample does not carry is missing too."""
    k = documented[0].kernel
    extra = replace(B.W, expectation_id=B.W.expectation_id + ".extra")
    plan = with_entries(B.PLAN, PlanEntry(extra, E.D1, {}), requirements=[Requirement(E.D1, B.VOLTAGE, frozenset({extra.expectation_id}))])
    assert gate(k, E.D1, B.VOLTAGE, now=B.received(17), plan=B.PLAN).eligible
    e = gate(k, E.D1, B.VOLTAGE, now=B.received(17), plan=plan)
    assert codes(e) == ["required_assessment_missing"] and extra.expectation_id in e.findings[0].detail
    w_only = AssessmentPlan("w-only", 1, B.PLAN.entries, (Requirement(E.D1, B.VOLTAGE, frozenset({B.W.expectation_id})),))
    assert codes(gate(k, E.D1, B.VOLTAGE, now=B.received(17), plan=w_only)) == ["required_assessment_missing"]


def test_B_F2_5_an_unevaluable_required_check_denies_even_beside_a_consistent_one(documented):
    k = documented[0].kernel
    bare = replace(B.PCT, expectation_id=B.PCT.expectation_id + ".without_context")
    plan = with_entries(B.PLAN, PlanEntry(bare, E.D1, {}), requirements=[Requirement(E.D1, B.VOLTAGE, frozenset({bare.expectation_id}))])
    e = gate(k, E.D1, B.VOLTAGE, now=B.received(17), plan=plan)
    assert codes(e) == ["required_assessment_unevaluable"] and {f.detail for f in e.findings} == {"context_missing"}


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


def test_B_F2_5_the_plan_is_explicit_versioned_checked_and_immutable():
    with pytest.raises(ValueError):
        PlanEntry(B.W, E.D1, {"nameplate_w": E.CONTEXT[E.D1]["nameplate_w"]})    # not a parameter of this binding
    with pytest.raises(ValueError):
        PlanEntry(B.PCT, E.D1, {"nameplate_w": 2500})                            # not a ContextValue
    for bad in (dict(resource_id=E.D1, property=B.VOLTAGE, any_of=frozenset()), dict(resource_id=E.D1, property=B.VOLTAGE, any_of={"x"}),
                dict(resource_id="", property=B.VOLTAGE, any_of=frozenset({"x"}))):
        with pytest.raises(ValueError):
            Requirement(**bad)
    entry = PlanEntry(B.W, E.D1, {})
    for bad in (dict(plan_id="", version=1, entries=()), dict(plan_id="p", version=0, entries=()),
                dict(plan_id="p", version=True, entries=()), dict(plan_id="p", version=1, entries=(entry, entry)),
                dict(plan_id="p", version=1, entries=(entry, PlanEntry(replace(B.W, statement="another declaration"), E.D2, {}))),
                dict(plan_id="p", version=1, entries=(entry,), requirements=(Requirement(E.D1, "discharge_line_temp_c", frozenset({B.W.expectation_id})),)),
                dict(plan_id="p", version=1, entries=(entry,), requirements=(Requirement(E.D2, B.VOLTAGE, frozenset({B.W.expectation_id})),))):
        with pytest.raises(ValueError):
            AssessmentPlan(**bad)
    assert B.cw3_plan().digest == B.PLAN.digest
    assert len({B.PLAN.digest, B.cw3_plan(version=2).digest, B.cw3_plan(required=frozenset()).digest}) == 3
    declared = {"nameplate_w": ContextValue(Fraction(2500), "W", "operator")}
    frozen = PlanEntry(B.PCT, E.D1, declared)
    declared["nameplate_w"] = ContextValue(Fraction(1000), "W", "edited later")
    assert frozen.context["nameplate_w"].value == 2500                           # a copy: later edits do not reach the plan
    with pytest.raises(TypeError):
        frozen.context["nameplate_w"] = ContextValue(Fraction(1000), "W", "edited")
    as_text = PlanEntry(B.PCT, E.D1, {"nameplate_w": ContextValue("2500", "W", "operator")})
    assert as_text.record() != PlanEntry(B.PCT, E.D1, {"nameplate_w": ContextValue(Fraction(2500), "W", "operator")}).record()


# ------------------------------------------------------------------ the pure core: what it is handed is checked

def test_B_F2_5_decide_is_what_gate_does(documented):
    k = documented[0].kernel
    for n, prop in ((17, B.VOLTAGE), (32, B.VOLTAGE), (35, B.CURRENT), (32, B.POWER_PCT)):
        assert decide(*inputs(k, E.D1, prop, now=B.received(n)), B.PLAN).decision_id == \
            gate(k, E.D1, prop, now=B.received(n), plan=B.PLAN).decision_id


@pytest.mark.parametrize("direction", ["older assessments", "newer assessments"])
def test_B_F2_5_assessments_from_another_horizon_are_rejected_not_combined(documented, direction):
    k = documented[0].kernel
    head = k.last_seq
    upto, other = (head, head - 1) if direction == "older assessments" else (head - 1, head)
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(17), upto=upto)
    _, _, mismatched = inputs(k, E.D1, B.VOLTAGE, now=B.received(17), upto=upto, assess_upto=other)
    assert decide(projection, evidence, current, B.PLAN).eligible
    for supplied in (mismatched, current + mismatched):
        e = decide(projection, evidence, supplied, B.PLAN)
        assert not e.eligible and Denial.KNOWLEDGE_MISMATCH in e.codes
        rejected = {f.assessment for f in e.findings if f.code is Denial.KNOWLEDGE_MISMATCH}
        assert {a["upto_seq"] for a in e.assessments if a["id"] in rejected} == {other}
    assert codes(decide(projection, evidence, mismatched, B.PLAN)) == ["knowledge_mismatch", "required_assessment_missing"]


def test_B_F2_5_assessments_of_another_declaration_or_context_are_rejected(documented):
    k = documented[0].kernel
    now = B.received(17)
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=now)
    newer = replace(B.PCT, version=2)
    restated = replace(B.PCT, statement="the same law, stated differently")              # same version, another digest
    for x, context in ((newer, E.CONTEXT[E.D1]), (restated, E.CONTEXT[E.D1]),
                       (B.PCT, {"nameplate_w": ContextValue(2400, "W", "another declaration (test)")}),   # evaluable, another value
                       (B.PCT, None)):                                                   # UNEVALUABLE: the plan's nameplate not used
        supplied = list(evaluate(k, x, resource_id=E.D1, now=E.EVALUATED_AT, context=context))
        for plan in (B.PLAN, B.cw3_plan(required=frozenset())):
            e = decide(projection, evidence, current + supplied, plan)
            assert not e.eligible and Denial.PLAN_MISMATCH in e.codes, (x.version, x.statement[:20], context)
    stale_plan = B.cw3_plan(version=2)
    stale_plan = AssessmentPlan(stale_plan.plan_id, 2, tuple(replace(x, expectation=newer) if x.expectation is B.PCT else x
                                                            for x in stale_plan.entries), stale_plan.requirements)
    e = decide(projection, evidence, current, stale_plan)                     # the plan moved on; these assessments did not
    assert not e.eligible and Denial.PLAN_MISMATCH in e.codes and e.plan[:2] == ("exp02.cw3.power_law", 2)


def test_B_F2_5_an_assessment_whose_record_does_not_follow_from_its_inputs_is_invalid(documented):
    """Forgeries of the contradicted frame-32 assessment, each handed to ``decide`` instead of the real one: never accepted,
    never an exception, always a typed ``assessment_invalid`` (malformed records included).  The last one is consistent in
    every respect but the declared alignment."""
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(32))
    (a,) = [a for a in covering(current, evidence, projection) if a.outcome is Outcome.CONTRADICTED]
    v = next(i for i in a.inputs if i.name == "V")
    c = next(i for i in a.inputs if i.name == "I")
    elsewhere = next(r for r in observations(k, E.D1, B.CURRENT, now=B.received(32), upto_seq=k.last_seq) if r.raw_seq != c.raw_seq)

    def swap(old, new):
        return tuple(new if i is old else i for i in a.inputs)

    forged = {
        "outcome": replace(a, outcome=Outcome.CONSISTENT),
        "outcome and margin": replace(a, outcome=Outcome.CONSISTENT, margin=-a.margin),
        "numbers": replace(a, lhs=a.lhs + 1, margin=a.margin - 1),
        "evaluated before receipt": replace(a, evaluated_at=a.subject.received_at - timedelta(seconds=1)),
        "tolerance": replace(a, tolerance=a.tolerance * 10),
        "basis described otherwise": replace(a, inputs=swap(v, replace(v, reported_value=Fraction(1)))),
        "UNEVALUABLE with numbers": replace(a, outcome=Outcome.UNEVALUABLE),
        "inputs reordered": replace(a, inputs=tuple(reversed(a.inputs))),
        "inputs about another resource": replace(a, subject=replace(a.subject, resource_id=E.D2),
                                                 inputs=tuple(replace(i, resource_id=E.D2) for i in a.inputs)),
        "inputs interpreted after the horizon": replace(a, subject=replace(a.subject, interpretation_seq=a.upto_seq + 1),
                                                        inputs=tuple(replace(i, interpretation_seq=a.upto_seq + 1) for i in a.inputs)),
        "input in another unit": replace(a, inputs=swap(c, replace(c, unit="mA"))),
        "reason naming nothing declared": replace(a, outcome=Outcome.UNEVALUABLE, lhs=None, rhs=None, margin=None,
                                                  unevaluable=(("Q", Why.INPUT_MISSING, "names no declared input"),)),
        "invalid input in an evaluable outcome": replace(a, inputs=swap(c, replace(c, quality="invalid"))),
        "input of another property": replace(a, inputs=swap(c, replace(c, property=B.VOLTAGE))),
        "input from another sample": replace(a, inputs=swap(c, replace(elsewhere, name="I"))),
        "reason that is not a declared reason": replace(a, outcome=Outcome.UNEVALUABLE, lhs=None, rhs=None, margin=None,
                                                        unevaluable=(("I", "input_missing", "a string, not a reason"),)),
        "digest that is not a digest": replace(a, expectation_digest=None),
        "context that is not a ContextValue": replace(a, context=(("nameplate_w", 2500),)),
        "evaluation time with no defined instant": replace(a, evaluated_at=datetime(2030, 1, 1)),
        "version that is not an integer": replace(a, expectation_version=Fraction(a.expectation_version)),
        "input received at no time": replace(a, inputs=swap(c, replace(c, received_at=None))),
        "input named by a list": replace(a, inputs=swap(c, replace(c, name=["I"]))),
        "subject observed at no defined instant": replace(a, subject=replace(v, observed_at=v.observed_at.replace(tzinfo=None)),
                                                          inputs=swap(v, replace(v, observed_at=v.observed_at.replace(tzinfo=None)))),
        "supporting observation with another ordinal": replace(a, subject=replace(v, ordinal=v.ordinal + 7),
                                                               inputs=swap(v, replace(v, ordinal=v.ordinal + 7))),
    }
    # The same swap with every number re-derived from the swapped inputs: only the declared alignment (CO_SAMPLED) refuses it.
    law = next(e.expectation for e in B.PLAN.entries if e.expectation.expectation_id == a.expectation_id)
    earlier = next(r for r in observations(k, E.D1, B.CURRENT, now=B.received(32), upto_seq=k.last_seq)
                   if r.raw_seq < c.raw_seq and r.quality == "valid" and r.unit == c.unit and r.value != c.value)
    resampled = replace(a, inputs=swap(c, replace(earlier, name="I")))
    values = {**{i.name: i.value for i in resampled.inputs}, **{n: cv.value for n, cv in resampled.context}}
    lhs, rhs = G._value(law.lhs, values), G._value(law.rhs, values)
    margin = G._margin(law, lhs, rhs)
    forged["input from another sample, numbers re-derived"] = replace(
        resampled, lhs=lhs, rhs=rhs, margin=margin, outcome=Outcome.CONTRADICTED if margin < 0 else Outcome.CONSISTENT)
    for name, f in forged.items():
        others = [x for x in current if x is not a]
        e = decide(projection, evidence, others + [f], B.PLAN)
        assert not e.eligible and Denial.ASSESSMENT_INVALID in e.codes, name
    e = decide(projection, evidence, [x for x in current if x is not a] + [forged["input from another sample, numbers re-derived"]], B.PLAN)
    assert any("co-sampled" in f.detail for f in e.findings if f.code is Denial.ASSESSMENT_INVALID)


def test_B_F2_5_two_different_assessments_of_one_subject_are_ambiguous(documented):
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(17))
    (a,) = covering(current, evidence, projection)
    other = replace(a, outcome=Outcome.UNEVALUABLE, inputs=(a.subject,), lhs=None, rhs=None, margin=None, not_distinguished=(),
                    unevaluable=(("V", Why.INPUT_MISSING, "a second reading of the same sample (test)"),))
    e = decide(projection, evidence, current + [other], B.PLAN)
    assert not e.eligible and codes(e) == ["assessment_ambiguous"]                # ambiguous, not also "missing"
    assert decide(projection, evidence, current + current, B.PLAN).decision_id == decide(projection, evidence, current, B.PLAN).decision_id


def test_B_F2_5_an_ambiguous_contradiction_is_still_a_contradiction(documented):
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(32))
    shadows = [replace(a, outcome=Outcome.UNEVALUABLE, inputs=(a.subject,), lhs=None, rhs=None, margin=None, not_distinguished=(),
                       unevaluable=(("V", Why.INPUT_MISSING, "shadow (test)"),)) for a in current if a.outcome is Outcome.CONTRADICTED]
    e = decide(projection, evidence, current + shadows, B.PLAN)
    assert {"contradicted", "assessment_ambiguous"} <= set(codes(e)) and "required_assessment_missing" not in codes(e)


def test_B_F2_5_evidence_must_be_the_projections_own(documented):
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(17))
    with pytest.raises(ValueError):
        decide(projection, {}, current, B.PLAN)
    foreign = {i: next(iter(observations(k, E.D1, B.CURRENT, now=B.received(17), upto_seq=k.last_seq))) for i in projection.supporting}
    with pytest.raises(ValueError):
        decide(projection, {**evidence, **foreign}, current, B.PLAN)
    wrong_ordinals = {i: input_ref(k.explain(i)) for i in evidence}               # identities without their ordinals
    assert any(observation_key(wrong_ordinals[i]) != observation_key(evidence[i]) for i in projection.supporting)
    e = decide(projection, wrong_ordinals, current, B.PLAN)                      # never a pass, and the detail names the cause
    assert not e.eligible and any("ordinal" in f.detail for f in e.findings if f.code is Denial.ASSESSMENT_INVALID)


def test_B_F2_5_assessments_about_another_resource_never_deny_even_when_stale_or_forged(documented):
    """Isolation holds for rejections too: what is wrong with an assessment of 2E90B4 is no reason to deny an answer about 7C41D9."""
    k = documented[0].kernel
    projection, evidence, current = inputs(k, E.D1, B.VOLTAGE, now=B.received(17))
    _, _, d2_stale = inputs(k, E.D2, B.VOLTAGE, now=B.received(17), assess_upto=k.last_seq - 1)
    _, _, d2_current = inputs(k, E.D2, B.VOLTAGE, now=B.received(17))
    d2_forged = [replace(a, tolerance=a.tolerance + 1) for a in d2_current] + [replace(a, expectation_digest=None) for a in d2_current]
    base = decide(projection, evidence, current, B.PLAN)
    assert base.eligible
    assert decide(projection, evidence, current + d2_stale + d2_forged, B.PLAN).decision_id == base.decision_id


def test_B_F2_5_a_malformed_record_bears_only_on_what_it_may_read(documented):
    """A malformed assessment of 7C41D9 denies the properties its references or its plan entry read (fail closed), and
    nothing else about 7C41D9."""
    k = documented[0].kernel
    now = B.received(17)
    _, _, d1 = inputs(k, E.D1, B.VOLTAGE, now=now)
    malformed = [replace(a, expectation_digest=None) for a in d1] + [replace(a, outcome="contradicted") for a in d1]
    for prop, bears in ((B.VOLTAGE, True), (B.CURRENT, True), ("discharge_temp_c", False), ("state", False)):
        projection = k.project(E.D1, prop, now=now)
        evidence = {r.obs_id: r for r in observations(k, E.D1, prop, now=now, upto_seq=k.last_seq)}
        _, _, own = inputs(k, E.D1, prop, now=now)
        base = decide(projection, evidence, own, B.PLAN)
        e = decide(projection, evidence, own + malformed, B.PLAN)
        if bears:
            assert not e.eligible and Denial.ASSESSMENT_INVALID in e.codes, prop
        else:
            assert projection.actionable and base.eligible and e.decision_id == base.decision_id, prop


def test_B_F2_5_at_one_horizon_an_assessments_content_does_not_depend_on_its_evaluation_time(documented, online):
    """Why "compatible evaluation context" compares the horizon, the declaration and the context, but not the evaluation time:
    at a fixed ``upto_seq`` the same assessments come out (by the gate's reference) whenever they are evaluated."""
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
