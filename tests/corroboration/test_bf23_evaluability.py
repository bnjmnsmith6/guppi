"""B-F2-3: genuine corroboration, and every evaluability rule (specification sections 4 and 11; A-1 to A-9, I-11, E-1, E-3).

Each test builds a synthetic installation from the declared models (``bf23_world``), changes one thing, and checks the
registered outcome and codes.  A known violation is never CONSISTENT or CONTRADICTED.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

import bf23_support as B
import bf23_world as W
from guppi.corroboration import parameters as P
from guppi.expectations import Outcome, Standing

LATER = timedelta(minutes=10)


def _query(s: W.Scenario):
    """A subject sample comfortably inside the next extension, and its reference window's end."""
    instant = s.inst.sample_instants(s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=3))[0]
    return instant, W.next_minute(instant)


def _codes(s, instant, **kw):
    result, a = W.ask(s, instant, **kw)
    return result, a, set(a.codes)


@pytest.fixture(scope="module")
def genuine():
    s = W.scenario()
    W.extend(s, 40)
    return s


def test_a_genuine_separated_meter_corroborates_the_subject_only(genuine):
    s = genuine
    for instant in s.inst.sample_instants(W.END + LATER, W.END + timedelta(minutes=30)):
        result, a = W.ask(s, instant)
        assert (a.outcome, a.level, a.codes, a.corroborates) == (Outcome.CONSISTENT, "evidenced", (), True), (instant, a.codes)
        assert result.standing is Standing.CORROBORATED
        assert a.accepted_common_modes == tuple(m for m, _ in P.ACCEPTED_COMMON_MODES)
        assert abs(a.lhs - a.rhs) <= a.tolerance and a.tolerance == P.tolerance(a.rhs, W.Fraction(25))
        assert all(v.endswith(":S-4") or v.endswith(":S-7") for _, v in a.cases) and len(a.cases) == 5


def test_the_w_binding_corroborates_too():
    s = W.scenario(resource=B.R2, level=1600.0, step=2200.0)
    instant, _ = _query(s)
    W.extend(s, 30)
    result, a = W.ask(s, instant)
    assert (a.outcome, a.level, a.corroborates, result.standing) == (Outcome.CONSISTENT, "evidenced", True, Standing.CORROBORATED)


def test_ten_watts_per_count_with_a_matching_plan_corroborates():
    s = W.scenario(nameplate_device=1000, nameplate_plan=1000, level=1850.0, step=2450.0)
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a = W.ask(s, instant)
    assert (a.outcome, a.corroborates) == (Outcome.CONSISTENT, True)
    assert a.tolerance == P.tolerance(a.rhs, W.Fraction(10))


def test_the_assessment_reproduces_and_an_earlier_horizon_is_stable():
    s = W.scenario()
    W.extend(s, 20)
    instant = s.inst.sample_instants(W.END, W.END + timedelta(minutes=12))[-1]
    horizon = s.kernel.last_seq
    first = W.ask(s, instant, upto_seq=horizon, now=W.END + timedelta(hours=2))[1]
    again = W.ask(s, instant, upto_seq=horizon, now=W.END + timedelta(hours=2))[1]
    assert first.assessment_id == again.assessment_id
    W.extend(s, 20)
    later = W.ask(s, instant, upto_seq=horizon, now=W.END + timedelta(hours=2))[1]
    assert later.assessment_id == first.assessment_id


def test_evaluation_writes_nothing(genuine):
    k = genuine.kernel
    before = (k.last_seq, k.verify_chain(), len(k.events()))
    W.ask(genuine, _query(genuine)[0])
    assert (k.last_seq, k.verify_chain(), len(k.events())) == before


# --------------------------------------------------------------------------- the reference reading (A-2, A-4, A-5, A-6)

def _mutated(reference_change):
    s = W.scenario()
    instant, t_r = _query(s)
    W.extend(s, 30, reference=lambda p: reference_change(p, t_r))
    return s, instant, t_r


def test_a_missing_reference_is_input_missing_and_never_borrowed():
    s, instant, t_r = _mutated(lambda p, t_r: None if p["end"] == t_r else p)
    _, a, codes = _codes(s, instant)
    assert a.outcome is Outcome.UNEVALUABLE and codes == {"input_missing"} and a.level is None


def test_a_late_reference_is_not_live():
    s, instant, _ = _mutated(lambda p, t_r: dict(p, received_at=p["received_at"] + timedelta(seconds=40)) if p["end"] == t_r else p)
    assert _codes(s, instant)[2] == {"reference_not_live"}


def test_an_early_reference_is_not_live():
    s, instant, _ = _mutated(lambda p, t_r: dict(p, received_at=t_r - timedelta(seconds=P.REFERENCE_CLOCK_OFFSET_S - W.B.standard_installations()[B.R1].o_m + 2))
                             if p["end"] == t_r else p)
    assert _codes(s, instant)[2] == {"reference_not_live"}


def test_a_frozen_reference_is_not_live():
    def freeze(p, t_r):
        if t_r - timedelta(minutes=3) <= p["end"] <= t_r:
            return W.with_meter(p, pw=1849)
        return p
    s, instant, _ = _mutated(freeze)
    assert "reference_not_live" in _codes(s, instant)[2]


def test_three_equal_readings_are_not_frozen():
    def three(p, t_r):
        return W.with_meter(p, pw=1849) if t_r - timedelta(minutes=2) <= p["end"] <= t_r else p
    s, instant, _ = _mutated(three)
    assert "reference_not_live" not in _codes(s, instant)[2]


def test_an_invalid_reference_is_input_invalid():
    s, instant, _ = _mutated(lambda p, t_r: W.with_meter(p, pw=25000) if p["end"] == t_r else p)
    assert _codes(s, instant)[2] == {"input_invalid"}


def test_two_different_readings_at_the_window_are_ambiguous():
    def twice(p, t_r):
        if p["end"] != t_r:
            return p
        return [p, W.with_meter(dict(p, received_at=p["received_at"] + timedelta(seconds=1)), pw=W.meter_json(p["payload"])["pw"] + 7)]
    s, instant, _ = _mutated(twice)
    assert _codes(s, instant)[2] == {"input_ambiguous"}


def test_an_identical_retransmission_is_not_ambiguous():
    def twice(p, t_r):
        return [p, dict(p, received_at=p["received_at"] + timedelta(seconds=2))] if p["end"] == t_r else p
    s, instant, _ = _mutated(twice)
    assert _codes(s, instant)[1].corroborates


def test_a_reading_off_the_minute_grid_is_reference_off_grid():
    def shift(p, t_r):
        if p["end"] != t_r:
            return p
        return W.with_meter(p, end=W.iso(t_r - timedelta(seconds=30)))
    s, instant, _ = _mutated(shift)
    assert _codes(s, instant)[2] == {"reference_off_grid"}


def test_a_sample_in_the_phase_dead_zone_is_not_aligned():
    s = W.scenario(sample_second=3)
    instant, _ = _query(s)
    W.extend(s, 30)
    assert "not_aligned" in _codes(s, instant)[2]


# --------------------------------------------------------------------------- the subject (A-1, A-7, A-8, E-3)

def _subject_mutated(change):
    s = W.scenario()
    instant, t_r = _query(s)
    W.extend(s, 30, subject=lambda p: change(p, instant))
    return s, instant


def _holds(p, instant):
    return instant in p["instants"]


def test_a_frame_whose_clock_is_far_ahead_of_receipt_is_outside_the_clock_bound():
    s, instant = _subject_mutated(lambda p, i: dict(p, received_at=p["received_at"] - timedelta(seconds=14)) if _holds(p, i) else p)
    assert "outside_applicability:clock_offset_bounds" in _codes(s, instant)[2]


def test_a_receipt_bounded_subject_is_unevaluable():
    s, instant = _subject_mutated(lambda p, i: dict(p, payload=W.rewrite_frame(p["payload"], header=lambda h: {k: v for k, v in h.items() if k != "TB"}))
                                  if _holds(p, i) else p)
    _, a, codes = _codes(s, instant)
    assert codes == {"receipt_bounded"}


def test_a_starting_compressor_is_outside_load_constancy():
    def starting(p, i):
        if not _holds(p, i):
            return p
        age = int((p["instants"][-1] - i).total_seconds()) // 5
        return dict(p, payload=W.rewrite_frame(p["payload"], sample=lambda a, v: dict(v, RS="1") if a == age else v))
    s, instant = _subject_mutated(starting)
    assert _codes(s, instant)[2] == {"outside_applicability:load_constancy"}


def test_a_neighbouring_state_change_is_outside_load_constancy():
    def neighbour_idle(p, i):
        target = i + timedelta(seconds=P.SUBJECT_PERIOD_S)
        if target not in p["instants"]:
            return p
        age = int((p["instants"][-1] - target).total_seconds()) // 5
        return dict(p, payload=W.rewrite_frame(p["payload"], sample=lambda a, v: dict(v, RS="0") if a == age else v))
    s, instant = _subject_mutated(neighbour_idle)
    assert _codes(s, instant)[2] == {"outside_applicability:load_constancy"}


def test_an_altered_duplicate_of_the_subject_is_ambiguous():
    s = W.scenario()
    instant, _ = _query(s)
    extra = []

    def keep(p):
        if instant in p["instants"]:
            age = int((p["instants"][-1] - instant).total_seconds()) // 5
            changed = W.rewrite_frame(p["payload"], sample=lambda a, v: dict(v, PWR=str(int(v["PWR"]) + 3)) if a == age else v)
            extra.append({"role": "subject", "received_at": p["received_at"] + timedelta(seconds=30), "payload": changed})
        return p
    W.extend(s, 0, subject=keep)                       # collect only
    W.extend(s, 30, subject=keep, extra=extra)
    assert _codes(s, instant)[2] == {"input_ambiguous"}


def test_a_missing_subject_is_input_missing():
    s = W.scenario()
    W.extend(s, 30)
    result, a = W.ask(s, W.END + timedelta(minutes=20, seconds=17))
    assert set(a.codes) == {"input_missing"} and result.standing is Standing.UNEVALUABLE


# --------------------------------------------------------------------------- steadiness of the meter (A-9)

def test_a_level_step_beside_the_window_is_outside_load_constancy():
    s, instant, _ = _mutated(lambda p, t_r: W.with_meter(p, pw=W.meter_json(p["payload"])["pw"] + 120)
                             if p["end"] == t_r + timedelta(minutes=1) else p)
    assert _codes(s, instant)[2] == {"outside_applicability:load_constancy"}


def test_a_missing_neighbour_window_leaves_steadiness_unverified():
    s, instant, _ = _mutated(lambda p, t_r: None if p["end"] == t_r - timedelta(minutes=1) else p)
    assert _codes(s, instant)[2] == {"steadiness_unverified"}


def test_a_neighbour_not_yet_known_is_resolved_at_a_later_horizon():
    s = W.scenario()
    instant, t_r = _query(s)
    W.extend(s, 30)
    after_reading = max(e["seq"] for e in s.kernel.events("raw") if e["at"] <= t_r + timedelta(seconds=40))
    early = W.ask(s, instant, upto_seq=after_reading, now=W.END + timedelta(hours=2))[1]
    assert "steadiness_unverified" in early.codes or "input_missing" in early.codes
    assert W.ask(s, instant, now=W.END + timedelta(hours=2))[1].corroborates


# --------------------------------------------------------------------------- I-11

def test_a_revoked_meter_mapping_gives_approval_not_in_force():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    instant = s.inst.sample_instants(W.END + LATER, W.END + timedelta(minutes=20))[0]
    mapping_id = s.world.mapping_ids[(s.meter_source, "1", 1)]
    s.kernel.revoke_mapping(mapping_id, actor="operator", rationale="test")
    assert _codes(s, instant)[2] == {"approval_not_in_force"}


def test_a_case_payload_used_as_a_subject_is_a_calibration_sample(genuine):
    instant = genuine.inst.sample_instants(W.T0 + timedelta(minutes=2), W.T0 + timedelta(minutes=5))[0]
    assert "calibration_sample" in _codes(genuine, instant)[2]


def test_an_unverified_derivation_is_unevaluable(tmp_path):
    s = W.scenario(db_path=str(tmp_path / "w.sqlite"))
    instant, _ = _query(s)
    W.extend(s, 30)
    instant = s.inst.sample_instants(W.END + LATER, W.END + timedelta(minutes=20))[0]
    s.kernel.close()
    adapters = {k: v for k, v in B.adapters().items() if k != "rm1@1"}
    from guppi.kernel import EvidenceKernel
    reopened = EvidenceKernel(str(tmp_path / "w.sqlite"), s.world.clock, adapters)
    s.world.kernel = reopened
    assert "derivation_unverified" in _codes(s, instant)[2]
