"""Experiment 02, first slice: B-F2-1 and B-F2-2 over Milestone A's unchanged CW-3 regression fixture.

B-F2-1  A declared cross-signal expectation "real power cannot exceed V x I (+ one PWR count)" flags all 7 in-range
        silent-change samples and none of the 34 controls; a flagged interpretation becomes contradicted evidence with its own
        provenance, not a silent drop.
B-F2-2  The same expectation bounds only from above: a downward change (W to kW) passes it, and the interpretation is still
        reported uncorroborated, never corroborated by the check.

docs/experiments/02-expectation-contract.md has the declaration, the contract and the results.
"""
from __future__ import annotations

import hashlib
from collections import Counter
from datetime import timedelta
from fractions import Fraction

import pytest

import exp02_support as E
import s3_support as S
from guppi.domains.electrical import BINDINGS, REAL_POWER_PCT_OF_NAMEPLATE, REAL_POWER_W
from guppi.expectations import Outcome, Sidedness, Standing, Why, observation_key, standing
from guppi.kernel import Reason, Status

PCT, WATTS = REAL_POWER_PCT_OF_NAMEPLATE.expectation_id, REAL_POWER_W.expectation_id


@pytest.fixture(scope="module")
def documented():
    world, receipts, ids = E.documented_world()
    return world, receipts, ids, E.assess(world.kernel)


def _unevaluable(a):
    return sorted({why.value for _, why, _ in a.unevaluable})


# ------------------------------------------------------------------ B-F2-1

def test_B_F2_1_flags_all_seven_in_range_silent_change_samples_and_none_of_the_34_controls(documented):
    world, receipts, _, assessments = documented
    joined = E.fixture_join([a for a in assessments if a.expectation_id == PCT], receipts)
    table = Counter((s["segment"], s["pwr_count"] <= 255, a.outcome) for s, a in joined)
    assert table == {
        ("silent_change", True, Outcome.CONTRADICTED): 7,         # the in-range silent change: every one found
        ("control", True, Outcome.CONSISTENT): 24,                # controls: none flagged ...
        ("control", True, Outcome.UNEVALUABLE): 10,               # ... and 10 not evaluable at all (below), not passed
        ("silent_change", False, Outcome.UNEVALUABLE): 23,        # out of range: the kernel already holds PWR invalid
    }
    assert len(joined) == 64 and sum(1 for s, _ in joined if s["segment"] == "control") == 34
    for s, a in joined:
        if a.outcome is Outcome.UNEVALUABLE:
            assert _unevaluable(a) == [Why.INPUT_INVALID.value]
            expected = "value_out_of_range" if s["segment"] == "silent_change" else "timestamp_ahead_of_receipt"
            assert a.subject.reasons == (expected,) == tuple(s["kernel"]["reasons"])
            assert a.lhs is a.rhs is a.margin is None                # no number was fabricated
        if s["segment"] == "control" and a.outcome is Outcome.UNEVALUABLE:
            assert {name for name, _, _ in a.unevaluable} == {"P_pct", "V", "I"}     # frames 22 and 25: all three inputs invalid
        assert bool(a.not_distinguished) == (a.outcome is Outcome.CONTRADICTED)     # only a contradiction lists explanations
        layer = {"internal_consistency_only", "one_sided", "context_assumed"} & set(a.uncertainties)
        assert layer == (set() if a.outcome is Outcome.UNEVALUABLE else {"internal_consistency_only", "one_sided", "context_assumed"})


def test_B_F2_1_kernel_independent_arithmetic_over_the_fixture_columns_agrees_with_the_engine(documented):
    """The declared relation as plain arithmetic over the fixture's own columns (no kernel, no engine): 30 of 30 silent-change
    samples violate it and 0 of 34 controls.  On every sample the engine could evaluate, it computed the same two numbers."""
    world, receipts, _, assessments = documented
    violates = lambda s: s["documented_meaning_w"] > Fraction(s["apparent_power_va"]) + 25          # noqa: E731
    samples = E.FIXTURE["samples"]
    assert sum(violates(s) for s in samples if s["segment"] == "silent_change") == 30
    assert sum(violates(s) for s in samples if s["segment"] == "control") == 0
    for s, a in E.fixture_join([a for a in assessments if a.expectation_id == PCT], receipts):
        if a.outcome is not Outcome.UNEVALUABLE:
            assert (a.lhs, a.rhs) == (Fraction(s["documented_meaning_w"]), Fraction(s["apparent_power_va"]))
            assert (a.outcome is Outcome.CONTRADICTED) == violates(s)


def test_B_F2_1_every_contradiction_is_a_typed_assessment_with_reproducible_provenance(documented):
    world, receipts, _, assessments = documented
    k = world.kernel
    raw_sha = {e["seq"]: hashlib.sha256(e["body"]).hexdigest() for e in k.events("raw")}
    frame_of = {r.raw_seq: n for n, r in receipts.items()}
    contradicted = [a for a in assessments if a.outcome is Outcome.CONTRADICTED]
    assert len(contradicted) == 7
    for a in contradicted:
        assert a.kind == "deviation" and a.expectation_id == PCT and a.expectation_version == 1
        assert a.expectation_digest == REAL_POWER_PCT_OF_NAMEPLATE.digest
        assert [i.name for i in a.inputs] == ["P_pct", "V", "I"]
        assert [i.property for i in a.inputs] == ["power_pct_of_nameplate", "line_voltage_v", "current_a"]
        assert len({(i.raw_seq, i.interpretation_seq, i.observed_at) for i in a.inputs}) == 1        # one sample of one payload
        for i in a.inputs:
            chain = k.explain(i.obs_id)                                                             # still there, unchanged
            assert chain.raw["seq"] == i.raw_seq and raw_sha[i.raw_seq] == i.payload_sha256 == chain.raw["body_sha256"]
            assert chain.interpretation["at_seq"] == i.interpretation_seq and chain.observation["mapping_id"] == i.mapping_id
            assert i.mapping_revision == 1 and i.adapter_sha256 == chain.interpretation["adapter_sha256"]
            assert i.quality == "valid" and i.received_at == S.RECEIVED[frame_of[i.raw_seq]] and frame_of[i.raw_seq] in S.SILENT_CHANGE
        assert a.subject.reported_value == a.subject.value and a.subject.reported_unit == "PWR_count" and a.subject.unit == "%"
        assert [(n, c.value, c.unit, c.provenance) for n, c in a.context] == [("nameplate_w", 2500, "W", E.NAMEPLATE_PROVENANCE)]
        assert a.assumptions == ("single_phase", "same_point_same_window", "rms_quantities", "approved_scalings", "error_budget",
                                 "nameplate_context")
        assert set(a.uncertainties) == {"meaning_uncorroborated", "internal_consistency_only", "one_sided", "context_assumed"}
        assert a.not_distinguished == (                                                            # detection, not diagnosis
            "real power overstated (for example, a changed meaning of the power field)", "current understated",
            "voltage understated", "an assumption does not hold (single_phase, same_point_same_window, rms_quantities, error_budget)",
            "the declared nameplate context higher than the NP programmed in the device")
        assert a.margin < 0 and a.margin == a.rhs + a.tolerance - a.lhs and a.tolerance == 25 and a.unit == "W"
        assert a.evaluated_at == E.EVALUATED_AT and a.upto_seq == k.last_seq and not a.corroborates
        assert set(a.record()) == {"kind", "expectation_id", "expectation_version", "expectation_digest", "resource_id", "subject",
                                   "outcome", "inputs", "context", "lhs", "rhs", "tolerance", "margin", "unit", "unevaluable",
                                   "uncertainties", "assumptions", "not_distinguished", "corroborates", "evaluated_at_us",
                                   "upto_seq"}                                                     # no cause, no diagnosis field


def test_B_F2_1_contradicted_evidence_stays_available_and_evaluation_changes_nothing():
    world, receipts, _ = E.documented_world()
    k = world.kernel

    def snapshot():
        derived = [k._conn.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() for table in ("interpretation", "observation")]
        return (k.last_seq, k.verify_chain(), [(e["seq"], e["kind"], e["body"]) for e in k.events()],
                k.project_all(now=E.EVALUATED_AT), derived)

    before = snapshot()
    assessments = E.assess(k)
    assert before == snapshot()
    for a in (a for a in assessments if a.outcome is Outcome.CONTRADICTED):
        for i in a.inputs:
            p = k.project(i.resource_id, i.property, now=E.EVALUATED_AT)
            assert i.obs_id in p.bucket_ids()                                     # in its projection's buckets, not dropped
            assert k.explain(i.obs_id).observation["value"] is not None
        assert a.subject.value == Fraction(a.subject.reported_value)               # still 41 % or so: kept exactly as interpreted


def test_B_F2_1_standing_implicates_every_input_and_never_corroborates(documented):
    _, _, _, assessments = documented
    contradicted = [a for a in assessments if a.outcome is Outcome.CONTRADICTED]
    for a in contradicted:
        assert {standing(observation_key(i), assessments) for i in a.inputs} == {Standing.CONTRADICTED}   # P, V and I alike
    standings = Counter(standing(observation_key(a.subject), assessments) for a in assessments)
    assert Standing.CORROBORATED not in standings
    assert standings[Standing.CONTRADICTED] == 7
    assert standings[Standing.UNEVALUABLE] == 33                                   # 23 out of range + 10 clock far ahead
    assert standings[Standing.UNCORROBORATED] == 24 + 88                           # the consistent controls + every firmware 1.x sample


def test_B_F2_1_firmware_1_samples_are_extra_controls_and_none_is_contradicted(documented):
    _, _, _, assessments = documented
    watts = [a for a in assessments if a.expectation_id == WATTS]
    assert len(watts) == 88 and {a.outcome for a in watts} == {Outcome.CONSISTENT}
    assert min(a.margin for a in watts) > 0
    bounded = [a for a in watts if a.subject.time_basis == "receipt_bounded"]
    assert len(bounded) == 3 and all("event_time_bounded" in a.uncertainties for a in bounded)   # no-clock frames: uncertain time, same verdict


# ------------------------------------------------------------------ B-F2-2

@pytest.fixture(scope="module")
def kilowatts():
    world, receipts, ids = E.documented_world()
    believed_at = E.operator_split(world, receipts, ids)
    frames = E.kilowatt_frames()
    seqs = E.deliver(world, frames)
    return world, receipts, ids, believed_at, frames, seqs, E.assess(world.kernel)


def test_B_F2_2_the_expectation_is_declared_as_an_upper_bound_that_cannot_corroborate():
    for x in BINDINGS:
        assert x.sidedness is Sidedness.UPPER_BOUND and not x.can_corroborate


def test_B_F2_2_a_silent_change_from_W_to_kW_passes_the_upper_bound_and_stays_uncorroborated(kilowatts):
    world, _, _, _, frames, seqs, assessments = kilowatts
    k = world.kernel
    kw = [a for a in assessments if a.subject.raw_seq in seqs]
    truth = {(seq, t["at"]): t for seq, f in zip(seqs, frames) for t in f["truth"]}
    assert len(kw) == 15 and {a.expectation_id for a in kw} == {WATTS}
    for a in kw:
        t = truth[(a.subject.raw_seq, a.subject.observed_at)]
        assert a.subject.value == t["pwr_count"] != t["true_power_w"]                 # the interpretation is wrong ...
        assert t["true_power_w"] >= 30 * max(1, t["pwr_count"])                         # ... by orders of magnitude
        assert a.outcome is Outcome.CONSISTENT and a.margin > 0                       # ... and passes: the bound cannot see it
        assert not a.corroborates and {"one_sided", "internal_consistency_only", "meaning_uncorroborated"} <= set(a.uncertainties)
        assert standing(observation_key(a.subject), assessments) is Standing.UNCORROBORATED
    assert all(standing(observation_key(a.subject), assessments) is not Standing.CORROBORATED for a in assessments)
    p = k.project(E.D1, "power_w", now=E.EVALUATED_AT - timedelta(minutes=40))
    assert p.status is Status.KNOWN and p.estimate in {0, 2}                         # the kW count, believed as watts ...
    assert Reason.MEANING_UNCORROBORATED in p.uncertainties and not p.actionable      # ... still marked, still not actionable


def test_B_F2_2_the_same_bytes_change_verdict_only_with_their_interpretation(kilowatts):
    """Bitemporal: at the knowledge time before the split the 7 contradictions reproduce exactly (same assessment ids as in a
    world that never split).  After it, the documented-meaning stretch stays consistent, the unknown stretch is unevaluable
    (PWR unauthorised) and the watts stretch is consistent.  No evidence was edited to get there."""
    world, receipts, _, believed_at, _, seqs, after = kilowatts
    k = world.kernel
    before = E.assess(k, upto_seq=believed_at)
    reference_world, _, _ = E.documented_world()
    reference = E.assess(reference_world.kernel)
    assert [a.assessment_id for a in before] == [a.assessment_id for a in reference]
    assert sum(a.outcome is Outcome.CONTRADICTED for a in before) == 7
    frame_of = {r.raw_seq: n for n, r in receipts.items()}
    outcome = {}
    for a in after:
        n = frame_of.get(a.subject.raw_seq)
        if n is not None and n >= 17 and n not in S.H_V2:
            outcome.setdefault(n, set()).add((a.expectation_id, a.outcome, tuple(_unevaluable(a))))
    assert not any(a.outcome is Outcome.CONTRADICTED for a in after)
    for n, seen in outcome.items():
        v2 = cw3_v2(n)
        if not v2:
            continue
        if n in S.CLOCK_FAR_AHEAD:
            assert seen == {(PCT, Outcome.UNEVALUABLE, ("input_invalid",))}
        elif n <= 19:
            assert seen == {(PCT, Outcome.CONSISTENT, ())}
        elif n < 31:
            assert seen == {(PCT, Outcome.UNEVALUABLE, ("input_invalid",))}
            assert all(a.subject.reasons == ("target_not_authorized",) for a in after if frame_of.get(a.subject.raw_seq) == n)
        else:
            assert seen == {(WATTS, Outcome.CONSISTENT, ())}
        revision = 2 if n <= 19 else 3 if n < 31 else 4                     # each verdict names the mapping revision it judged
        assert {a.subject.mapping_revision for a in after if frame_of.get(a.subject.raw_seq) == n} == {revision}
    assert k.verify_chain() is None


def cw3_v2(n: int) -> bool:
    return "|FV=2" in S.text(n)


def test_LIMIT_B_F2_5_contradicted_current_and_voltage_still_support_an_actionable_projection(documented):
    """Pins today's gap, which B-F2-5 must close.  The expectation layer only reads, so a contradiction changes no kernel
    status.  PWR is held back only because Milestone A marks it ``requires_corroboration``.  The current and voltage of a
    contradicted sample carry no such mark, and the kernel serves them KNOWN and actionable."""
    world, _, _, assessments = documented
    k = world.kernel
    served = []
    for a in (a for a in assessments if a.outcome is Outcome.CONTRADICTED):
        v = next(i for i in a.inputs if i.name == "V")
        p = k.project(v.resource_id, v.property, now=v.received_at + timedelta(seconds=1))
        if v.obs_id in p.supporting:
            served.append(p)
    assert served and all(p.status is Status.KNOWN and p.actionable for p in served)
