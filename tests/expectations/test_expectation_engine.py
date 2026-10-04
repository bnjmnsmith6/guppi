"""The relation engine and the contract's vocabulary, on hand-built CW-3 frames delivered into Milestone A's world.

Each rule of "Unevaluable is explicit" (docs/experiments/02-expectation-contract.md) has a case here: missing, not
co-sampled (same payload, and a separate overlapping payload), invalid, ambiguous, wrong unit and missing context all give
UNEVALUABLE with their reason, never CONSISTENT.  These are the implementer's own cases; the withheld ones are separate.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from fractions import Fraction

import pytest

import exp02_support as E
import s3_support as S
from guppi.domains.electrical import REAL_POWER_PCT_OF_NAMEPLATE, REAL_POWER_W, real_power_le_apparent_power
from guppi.expectations import (
    ContextValue, Expectation, ObservedInput, Outcome, Sidedness, Standing, Term, evaluate, observation_key, standing,
)
from guppi.expectations.engine import _judge
from guppi.kernel import EvidenceKernel

T = S.RECEIVED[35] + timedelta(minutes=40)
RUN = [("RS", "2"), ("PWR", "84"), ("IC", "1006"), ("VL", "2403")]          # 2100 W vs 2417.4 VA: consistent


def run(frames, *, context=E.CONTEXT[E.D1], expectation=REAL_POWER_PCT_OF_NAMEPLATE):
    world, _, _ = E.documented_world()
    seqs = E.deliver(world, frames)
    found = [a for a in evaluate(world.kernel, expectation, resource_id=E.D1, now=E.EVALUATED_AT, context=context)
             if a.subject.raw_seq in seqs]
    return world, found


def reasons(a):
    return sorted((name, why.value) for name, why, _ in a.unevaluable)


def without(fields, *keys):
    return [(k, v) for k, v in fields if k not in keys]


def test_a_co_sampled_consistent_reading():
    _, [a] = run([E.r_frame([(0, RUN)], T)])
    assert a.outcome is Outcome.CONSISTENT and (a.lhs, a.rhs) == (2100, Fraction(10060 * 2403, 10000)) and a.margin > 0


def test_a_missing_input_is_unevaluable_not_a_pass():
    _, [a] = run([E.r_frame([(0, without(RUN, "IC"))], T)])
    assert a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("I", "input_missing")] and a.lhs is None


def test_an_input_reported_only_for_another_sample_of_the_payload_is_not_co_sampled():
    _, [a] = run([E.r_frame([(24, without(RUN, "IC")), (0, without(RUN, "PWR"))], T)])
    assert a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("I", "input_not_co_sampled")]


def test_an_input_delivered_in_a_separate_payload_is_never_paired_even_when_the_times_overlap():
    """No device clock: both frames' samples have receipt-bounded intervals that overlap.  Overlap is not co-sampling."""
    frames = [E.r_frame([(0, without(RUN, "IC"))], T, clock_lag_s=None, sq=61),
              E.r_frame([(0, without(RUN, "PWR", "VL"))], T + timedelta(seconds=20), clock_lag_s=None, sq=62)]
    _, [a] = run(frames)
    assert a.subject.time_basis == "receipt_bounded"
    assert a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("I", "input_not_co_sampled")]


def test_only_older_inputs_are_never_paired():
    frames = [E.r_frame([(0, RUN)], T, sq=61), E.r_frame([(0, without(RUN, "IC", "VL"))], T + timedelta(minutes=2), sq=62)]
    _, [older, latest] = run(frames)
    assert older.outcome is Outcome.CONSISTENT
    assert latest.outcome is Outcome.UNEVALUABLE and reasons(latest) == [("I", "input_missing"), ("V", "input_missing")]


def test_an_invalid_input_is_unevaluable_and_names_the_kernels_reason():
    _, [a] = run([E.r_frame([(0, [("RS", "2"), ("PWR", "84"), ("IC", "1006"), ("VL", "3500")])], T)])      # 350 V: out of range
    assert a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("V", "input_invalid")]
    assert "value_out_of_range" in a.unevaluable[0][2] and a.inputs[1].quality == "invalid"


def test_two_samples_claiming_the_same_instant_are_ambiguous():
    other = [("RS", "2"), ("PWR", "84"), ("IC", "990"), ("VL", "2399")]
    _, found = run([E.r_frame([(0, RUN), (0, other)], T)])
    assert len(found) == 2
    assert all(a.outcome is Outcome.UNEVALUABLE and
               reasons(a) == [("I", "input_ambiguous"), ("P_pct", "input_ambiguous"), ("V", "input_ambiguous")] for a in found)


@pytest.mark.parametrize("second", ["3", "150"])
def test_a_second_subject_reading_for_the_same_instant_is_ambiguous_and_never_borrows_the_other_records_inputs(second):
    """Review finding: a PWR-only record at the instant of a full one must not be paired with the full record's V and I, and the
    full record must not pass while another reading of the same sample exists."""
    _, found = run([E.r_frame([(0, RUN), (0, [("RS", "2"), ("PWR", second)])], T)])
    assert len(found) == 2
    assert all(a.outcome is Outcome.UNEVALUABLE and ("P_pct", "input_ambiguous") in reasons(a) for a in found)


def test_identical_duplicate_records_are_distinct_observations_with_distinct_assessments():
    _, found = run([E.r_frame([(0, RUN), (0, RUN)], T)])
    assert len({observation_key(a.subject) for a in found}) == 2 and len({a.assessment_id for a in found}) == 2
    assert sorted(a.subject.ordinal for a in found) == [0, 1]


@pytest.mark.parametrize("value", [Fraction(0), Fraction(-2500), 2500.0, None, "2500", True, Fraction(6000), Fraction(2501)])
def test_a_context_that_is_not_an_exact_number_in_the_declared_range_is_unevaluable(value):
    """Review findings: 0 W or a negative nameplate would fabricate a pass; a float breaks exact arithmetic; above 2500 W one
    count exceeds the 25 W allowance, so correct readings would false-alarm (the % binding is declared up to 2500 W)."""
    _, [a] = run([E.r_frame([(0, [("RS", "2"), ("PWR", "200"), ("IC", "1006"), ("VL", "2403")])], T)],
                 context={"nameplate_w": ContextValue(value, "W", "test")})
    assert a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("nameplate_w", "context_invalid")] and a.lhs is None


@pytest.mark.parametrize("provenance", [None, "", 42])
def test_a_context_without_a_stated_provenance_is_unevaluable(provenance):
    _, [a] = run([E.r_frame([(0, RUN)], T)], context={"nameplate_w": ContextValue(Fraction(2500), "W", provenance)})
    assert a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("nameplate_w", "context_invalid")]


def test_an_exact_integer_context_is_accepted_and_recorded_exactly():
    _, [a] = run([E.r_frame([(0, RUN)], T)], context={"nameplate_w": ContextValue(2000, "W", "test")})
    assert a.outcome is Outcome.CONSISTENT and a.lhs == 1680 and a.context[0][1].value == Fraction(2000)
    assert isinstance(a.context[0][1].value, Fraction)


def test_a_missing_or_mis_unitised_context_is_unevaluable():
    _, [a] = run([E.r_frame([(0, RUN)], T)], context=None)
    assert a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("nameplate_w", "context_missing")]
    _, [b] = run([E.r_frame([(0, RUN)], T)], context={"nameplate_w": ContextValue(Fraction(5, 2), "kW", "test")})
    assert b.outcome is Outcome.UNEVALUABLE and reasons(b) == [("nameplate_w", "unit_mismatch")]


def test_an_observed_input_in_another_unit_than_declared_is_unevaluable():
    kilovolts = replace(REAL_POWER_W, expectation_id="test.kilovolts", inputs=(
        REAL_POWER_W.inputs[0], ObservedInput("V", "line_voltage_v", "kV"), REAL_POWER_W.inputs[2]))
    world, _, _ = E.documented_world()
    found = evaluate(world.kernel, kilovolts, resource_id=E.D2, now=E.EVALUATED_AT)
    assert found and all(a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("V", "unit_mismatch")] for a in found)


@pytest.mark.parametrize("ic, outcome, margin", [(100, Outcome.CONSISTENT, 0), (99, Outcome.CONTRADICTED, Fraction(-9, 4))])
def test_the_tolerance_boundary_is_exact(ic, outcome, margin):
    """10 % of 2500 W = 250 W against 225.0 V x I + 25 W: at exactly 1.00 A the bound holds with zero margin (consistent);
    at 0.99 A it is exceeded by 2.25 W (contradicted).  Exact arithmetic, no float."""
    _, [a] = run([E.r_frame([(0, [("RS", "2"), ("PWR", "10"), ("IC", str(ic)), ("VL", "2250")])], T)])
    assert (a.outcome, a.margin) == (outcome, margin)


def test_judge_for_each_sidedness():
    assert _judge(Sidedness.UPPER_BOUND, Fraction(125), Fraction(100), Fraction(25)) == (Outcome.CONSISTENT, 0)
    assert _judge(Sidedness.UPPER_BOUND, Fraction(-1000), Fraction(100), Fraction(25))[0] is Outcome.CONSISTENT   # blind below
    assert _judge(Sidedness.LOWER_BOUND, Fraction(75), Fraction(100), Fraction(25)) == (Outcome.CONSISTENT, 0)
    assert _judge(Sidedness.LOWER_BOUND, Fraction(74), Fraction(100), Fraction(25))[0] is Outcome.CONTRADICTED
    assert _judge(Sidedness.LOWER_BOUND, Fraction(10**6), Fraction(100), Fraction(25))[0] is Outcome.CONSISTENT  # blind above
    assert _judge(Sidedness.TWO_SIDED, Fraction(126), Fraction(100), Fraction(25))[0] is Outcome.CONTRADICTED
    assert _judge(Sidedness.TWO_SIDED, Fraction(74), Fraction(100), Fraction(25))[0] is Outcome.CONTRADICTED
    assert _judge(Sidedness.TWO_SIDED, Fraction(75), Fraction(100), Fraction(25)) == (Outcome.CONSISTENT, 0)


def test_a_declaration_is_checked_and_any_change_changes_its_digest():
    base = REAL_POWER_W
    with pytest.raises(ValueError):
        replace(base, subject="nope")
    with pytest.raises(ValueError):
        replace(base, rhs=(Term(Fraction(1), ("V",)),))                     # I declared but unused
    with pytest.raises(ValueError):
        replace(base, tolerance=Fraction(-1))
    with pytest.raises(ValueError):
        replace(base, version=0)
    with pytest.raises(ValueError):
        replace(base, inputs=(*base.inputs, ObservedInput("V2", "line_voltage_v", "V")),
                rhs=(Term(Fraction(1), ("V", "I", "V2")),))                    # two inputs bound to one property
    with pytest.raises(ValueError):
        replace(base, inputs=(base.inputs[0], ObservedInput("V", "line_voltage_v", "V"), ObservedInput("V", "current_a", "A")))
    with pytest.raises(ValueError):
        replace(base, lhs=(Term(1.0, ("P",)),))                                  # a float coefficient
    for field, value in (("independence", "independent_sources"), ("sidedness", "two_sided"), ("alignment", "anything")):
        with pytest.raises(ValueError):                                          # the reserved CORROBORATED stays unreachable:
            replace(base, **{field: value})                                      # no value outside the declared vocabularies
    with pytest.raises(ValueError):
        real_power_le_apparent_power("power_kw")
    variants = [replace(base, version=2), replace(base, tolerance=Fraction(26)), replace(base, sidedness=Sidedness.TWO_SIDED),
                replace(base, assumptions=base.assumptions[:-1]), replace(base, statement=base.statement + " "),
                replace(base, inputs=(ObservedInput("P", "power_kw", "W"), *base.inputs[1:])),
                replace(base, lhs=(Term(Fraction(2), ("P",)),)), replace(base, not_distinguished=base.not_distinguished[:-1]),
                replace(REAL_POWER_PCT_OF_NAMEPLATE, context=(replace(REAL_POWER_PCT_OF_NAMEPLATE.context[0], maximum=None),))]
    assert len({base.digest, REAL_POWER_PCT_OF_NAMEPLATE.digest, *(v.digest for v in variants)}) == 2 + len(variants)
    assert isinstance(base, Expectation) and base.digest == real_power_le_apparent_power("power_w").digest


def test_a_two_sided_relation_over_one_payload_still_cannot_corroborate():
    """Review finding: signals from one payload must never vouch for themselves, whatever the sidedness."""
    two = replace(REAL_POWER_W, expectation_id="test.two_sided", sidedness=Sidedness.TWO_SIDED, tolerance=Fraction(10**6))
    assert not two.can_corroborate
    world, _, _ = E.documented_world()
    found = evaluate(world.kernel, two, resource_id=E.D2, now=E.EVALUATED_AT)
    assert found and all(a.outcome is Outcome.CONSISTENT and not a.corroborates for a in found)
    assert {standing(observation_key(a.subject), found) for a in found} == {Standing.UNCORROBORATED}


def test_a_revoked_meaning_is_not_evidence_but_its_earlier_verdicts_stay_reproducible():
    """Review finding: revoking the % mapping (without any reinterpretation) withdraws those interpretations, so no verdict is
    given on them now; at the knowledge time before the revocation the 7 contradictions are reproduced exactly."""
    world, _, ids = E.documented_world()
    k = world.kernel
    before_seq = k.last_seq
    before = evaluate(k, REAL_POWER_PCT_OF_NAMEPLATE, resource_id=E.D1, now=E.EVALUATED_AT, context=E.CONTEXT[E.D1])
    k.revoke_mapping(ids["2"], actor="operator", rationale="meaning in doubt")
    assert evaluate(k, REAL_POWER_PCT_OF_NAMEPLATE, resource_id=E.D1, now=E.EVALUATED_AT, context=E.CONTEXT[E.D1]) == ()
    again = evaluate(k, REAL_POWER_PCT_OF_NAMEPLATE, resource_id=E.D1, now=E.EVALUATED_AT, context=E.CONTEXT[E.D1], upto_seq=before_seq)
    assert [a.assessment_id for a in again] == [a.assessment_id for a in before]
    assert sum(a.outcome is Outcome.CONTRADICTED for a in again) == 7


def test_uncertainty_of_any_input_reaches_the_assessment_not_only_the_subjects():
    """With voltage as the subject, the power input's meaning_uncorroborated must still be carried."""
    by_voltage = replace(REAL_POWER_W, expectation_id="test.by_voltage", subject="V")
    world, _, _ = E.documented_world()
    found = evaluate(world.kernel, by_voltage, resource_id=E.D2, now=E.EVALUATED_AT)
    assert found and all(a.subject.property == "line_voltage_v" and "meaning_uncorroborated" not in a.subject.uncertainties
                         and "meaning_uncorroborated" in a.uncertainties for a in found)


def test_evaluation_before_the_evidence_was_received_is_refused():
    world, _, _ = E.documented_world()
    with pytest.raises(ValueError, match="precedes the receipt"):
        evaluate(world.kernel, REAL_POWER_W, resource_id=E.D2, now=S.RECEIVED[1])


def test_knowledge_time_beyond_the_ledger_is_the_ledger():
    world, _, _ = E.documented_world()
    k = world.kernel
    assert [a.assessment_id for a in evaluate(k, REAL_POWER_W, resource_id=E.D2, now=E.EVALUATED_AT, upto_seq=10**9)] == \
           [a.assessment_id for a in evaluate(k, REAL_POWER_W, resource_id=E.D2, now=E.EVALUATED_AT)]


def test_an_undeclared_resource_is_judged_on_each_raws_latest_interpretation_only():
    """Review finding: for a device nobody registered the projection cannot mark superseded interpretations."""
    world, _, _ = E.documented_world()
    k = world.kernel
    frame = E.r_frame([(0, RUN)], T, device="ABCDEF", fv="10401")
    world.clock.set(frame["received_at"])
    seq = k.ingest("cw3-collector", frame["payload"]).raw_seq
    first = k.reinterpret([seq], actor="operator")
    second = k.reinterpret([seq], actor="operator")
    [a] = evaluate(k, REAL_POWER_W, resource_id="hvac.compressor.abcdef", now=E.EVALUATED_AT)
    assert a.outcome is Outcome.UNEVALUABLE and a.subject.reasons == ("target_not_authorized",)
    assert a.subject.interpretation_seq == second > first


def test_overlap_edges():
    from guppi.expectations.engine import overlaps
    world, _, _ = E.documented_world()
    [a] = [x for x in E.assess(world.kernel, resources=(E.D2,)) if x.subject.time_basis == "receipt_bounded"][:1]
    s = a.subject
    at = lambda lo, hi: replace(s, observed_earliest=lo, observed_latest=hi)                    # noqa: E731
    t0, t1, t2 = s.observed_latest, s.observed_latest + timedelta(seconds=1), s.observed_latest + timedelta(seconds=2)
    assert overlaps(at(t0, t1), at(t1, t2))                                     # touching intervals share an instant
    assert not overlaps(at(t0, t0), at(t1, t2))
    assert overlaps(at(None, t0), at(t0 - timedelta(days=999), t0 - timedelta(days=998)))     # unbounded earliest end
    assert not overlaps(at(None, None), at(None, t2)) and not overlaps(at(None, t2), at(None, None))   # no usable time


def test_observation_identity_fields():
    world, _, _ = E.documented_world()
    s = E.assess(world.kernel, resources=(E.D2,))[0].subject
    key = observation_key(s)
    assert all(observation_key(replace(s, **change)) != key for change in (
        {"raw_seq": s.raw_seq + 1}, {"interpretation_seq": s.interpretation_seq + 1}, {"resource_id": "other"},
        {"property": "other"}, {"ordinal": s.ordinal + 1}, {"observed_at": None}))
    assert observation_key(replace(s, obs_id=s.obs_id + 1000, name="X")) == key            # session handles are not identity


def test_the_canonical_record_carries_provenance_and_times_but_no_session_handles():
    world, _, _ = E.documented_world()
    a = E.assess(world.kernel, resources=(E.D1,))[0]
    stable, session = a.record(session=False), a.record()
    assert "obs_id" not in str(stable) and all("obs_id" in i for i in session["inputs"])
    assert stable["evaluated_at_us"] and stable["upto_seq"] == world.kernel.last_seq
    assert {"raw_seq", "payload_sha256", "interpretation_seq", "mapping_id", "mapping_revision", "adapter_sha256", "ordinal",
            "observed_earliest_us", "observed_latest_us", "received_at_us", "quality", "reasons", "uncertainties"} <= set(stable["inputs"][0])


def test_standing_precedence_and_that_only_a_corroborating_outcome_could_corroborate():
    world, _, _ = E.documented_world()
    found = E.assess(world.kernel, resources=(E.D2,))
    a = found[0]
    key = observation_key(a.subject)
    assert standing(key, [a]) is Standing.UNCORROBORATED
    assert standing(key, [replace(a, corroborates=True)]) is Standing.CORROBORATED          # the reserved path, by construction only
    assert standing(key, [a, replace(a, outcome=Outcome.CONTRADICTED)]) is Standing.CONTRADICTED
    assert standing(key, [replace(a, corroborates=True), replace(a, outcome=Outcome.CONTRADICTED)]) is Standing.CONTRADICTED
    assert standing(key, [replace(a, outcome=Outcome.UNEVALUABLE)]) is Standing.UNEVALUABLE
    assert standing(key, []) is Standing.UNEVALUABLE
    assert not any(x.corroborates for x in found)


def test_assessments_reproduce_exactly_across_worlds_and_a_rebuild(tmp_path):
    first, _, _ = E.documented_world()
    second, _, _ = E.documented_world()
    ids = [a.assessment_id for a in E.assess(first.kernel)]
    assert ids == [a.assessment_id for a in E.assess(second.kernel)] and len(set(ids)) == len(ids)
    rebuilt = first.kernel.rebuild_into(tmp_path / "rebuilt.db")
    try:
        assert [a.assessment_id for a in E.assess(rebuilt)] == ids
    finally:
        rebuilt.close()


def test_an_unverified_derivation_keeps_its_verdict_but_says_so(tmp_path):
    """Reopened without the CW-3 adapter, the kernel restores the derivations unverified.  The assessments keep their outcomes
    and carry the kernel's ``derivation_unverified``: an uncertain result, not a silent one."""
    world, _, _ = E.documented_world(db_path=str(tmp_path / "evidence.db"))
    verified = E.assess(world.kernel)
    world.kernel.close()
    reopened = EvidenceKernel(str(tmp_path / "evidence.db"), world.clock, {})
    try:
        restored = E.assess(reopened)
        assert [a.outcome for a in restored] == [a.outcome for a in verified]
        assert all("derivation_unverified" in a.uncertainties for a in restored if a.subject.resource_id == E.D1)
        assert not any("derivation_unverified" in a.uncertainties for a in verified)
    finally:
        reopened.close()
