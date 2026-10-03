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
    assert all(a.outcome is Outcome.UNEVALUABLE and reasons(a) == [("I", "input_ambiguous"), ("V", "input_ambiguous")] for a in found)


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
        real_power_le_apparent_power("power_kw")
    variants = [replace(base, version=2), replace(base, tolerance=Fraction(26)), replace(base, sidedness=Sidedness.TWO_SIDED),
                replace(base, assumptions=base.assumptions[:-1]), replace(base, statement=base.statement + " ")]
    assert len({base.digest, *(v.digest for v in variants)}) == 1 + len(variants)
    assert isinstance(base, Expectation) and base.digest == real_power_le_apparent_power("power_w").digest


def test_standing_precedence_and_that_only_a_corroborating_outcome_could_corroborate():
    world, _, _ = E.documented_world()
    found = E.assess(world.kernel, resources=(E.D2,))
    a = found[0]
    key = observation_key(a.subject)
    assert standing(key, [a]) is Standing.UNCORROBORATED
    assert standing(key, [replace(a, corroborates=True)]) is Standing.CORROBORATED          # the reserved path, by construction only
    assert standing(key, [a, replace(a, outcome=Outcome.CONTRADICTED)]) is Standing.CONTRADICTED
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
