"""B-F2-3: independence established from evidence, not from different source identifiers (specification sections 7 and 8;
I-1 to I-10, S-1 to S-9).  Every reference below the required level is inadmissible: UNEVALUABLE, never corroborating
and never contradicting."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from fractions import Fraction

import pytest

import bf23_support as B
import bf23_world as W
from bf23_sim import Segment
from guppi.corroboration import parameters as P
from guppi.corroboration.evidence import EvidenceView
from guppi.corroboration.independence import adapters_shared, assess as assess_independence
from guppi.expectations import Outcome, Standing
from guppi.kernel.interpret import adapter_identity, module_sha256

LATER = timedelta(minutes=10)
SHARED_CT = {"cw3.I": "cw3.ct", "cw3.V": "cw3.vt", "rm.I": "cw3.ct", "rm.V": "rm.vt"}
SHARED_VT = {"cw3.I": "cw3.ct", "cw3.V": "cw3.vt", "rm.I": "rm.ct", "rm.V": "cw3.vt"}


def _query(s):
    instant = s.inst.sample_instants(s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=3))[0]
    return instant, W.next_minute(instant)


def _assess(s, instant, **kw):
    result, a = W.ask(s, instant, **kw)
    return result, a, set(a.codes)


def _inadmissible(a, level):
    assert a.outcome is Outcome.UNEVALUABLE and not a.corroborates and a.level == level
    assert {"reference_not_admissible", f"independence_{level}"} <= set(a.codes)


# --------------------------------------------------------------------------- echoes (R-5, A-2)

def _echo_world(rule, minutes=40, start_after=timedelta(0)):
    """The meter source replaced by an echo of the CW-3 from ``start_after`` past the scenario's end (exact multiples)."""
    s = W.scenario()
    instant, _ = _query(s)
    instant = s.inst.sample_instants(s.subject_from + timedelta(minutes=minutes - 8), s.subject_from + timedelta(minutes=minutes - 4))[0]
    begin = s.meter_from + start_after
    samples = s.inst.sample_instants(W.T0, s.subject_from + timedelta(minutes=minutes + 5))

    def echo(p):
        if p["end"] - timedelta(seconds=s.meter_inst.o_m) < begin:
            return p
        return W.with_meter(p, pw=rule(s, samples, p["end"]))
    W.extend(s, minutes, reference=echo)
    return s, instant


def _aligned(s, samples, end):
    before = [t for t in samples if t < end]
    return 25 * W.count_at(s, before[-1])


def _sample_lag(d):
    def rule(s, samples, end):
        before = [t for t in samples if t < end]
        return 25 * W.count_at(s, before[-1 - d])
    return rule


@pytest.mark.parametrize("rule", [_aligned, _sample_lag(5), _sample_lag(9)], ids=["aligned", "lag5", "lag9"])
def test_an_exact_echo_is_refused(rule):
    s, instant = _echo_world(rule)
    _, a, codes = _assess(s, instant)
    assert a.outcome is Outcome.UNEVALUABLE and not a.corroborates, codes        # refused (R-5, A-6, or A-9 on its jumps)


def test_an_aligned_echo_is_caught_by_values_derived_when_decisive():
    s, instant = _echo_world(_aligned)
    _, a, codes = _assess(s, instant)
    if "reference_not_live" not in codes:
        assert "values_derived" in codes or "r5_undetermined" in codes
        assert a.level in ("shared_lineage", "undetermined")


def test_an_echo_with_copied_off_grid_timestamps_is_off_grid():
    s = W.scenario()
    instant, t_r = _query(s)

    def copy_time(p):
        return W.with_meter(p, end=W.iso(p["end"] - timedelta(seconds=30)))
    W.extend(s, 30, reference=copy_time)
    assert _assess(s, instant)[2] == {"reference_off_grid"}


def test_an_echo_started_just_now_is_not_yet_refusable_and_is_the_declared_mode():
    """Fewer than k of the n R-5 pairs are echoed: section 9 declares it (firmware_data_path_identity)."""
    s = W.scenario()
    instant, t_r = _query(s)
    samples = s.inst.sample_instants(W.T0, s.subject_from + timedelta(minutes=40))
    begin = t_r - timedelta(minutes=2)
    W.extend(s, 30, reference=lambda p: W.with_meter(p, pw=_aligned(s, samples, p["end"])) if p["end"] >= begin else p)
    _, a = W.ask(s, instant)
    assert "values_derived" not in a.codes


def test_r5_without_eight_pairs_is_undetermined():
    s = W.scenario()
    early = s.inst.sample_instants(B.T_TRAFFIC + timedelta(minutes=6), B.T_TRAFFIC + timedelta(minutes=9))[0]
    assert "r5_undetermined" in W.ask(s, early)[1].codes


# --------------------------------------------------------------------------- shared elements and the wrong feed (R-4)

@pytest.mark.parametrize("topology, element", [(SHARED_CT, "current_sensor"), (SHARED_VT, "voltage_sense")], ids=["ct", "vt"])
def test_a_shared_sensor_fails_its_separation_cases(topology, element):
    s = W.scenario(topology=topology)
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "shared_lineage")
    assert {f"shared_element:subject.{element}", f"shared_element:reference.{element}"} <= codes
    assert sum(v.startswith("fails:S-6") for _, v in a.cases) == 2


def test_a_meter_on_another_feed_fails_the_common_response():
    def other_feed(inst):
        return replace(inst, seed=inst.seed + 1, schedule=[Segment(B.T_TRAFFIC - timedelta(hours=1), W.END + timedelta(days=9), "running", 1850.0)])
    s = W.scenario(meter_inst=other_feed)
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "different_measurand")
    assert "common_response_failed" in codes


def test_a_declared_shared_element_is_shared_lineage():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    s.world.context.register_declaration(dict(s.declaration, version=2, shared_elements=["subject.current_sensor"]), s.kernel.last_seq)
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "shared_lineage")
    assert "shared_element:subject.current_sensor" in codes


def test_no_declaration_is_undetermined_and_asserts_nothing():
    s = W.scenario(declare=False)
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "undetermined")
    assert "lineage_undeclared" in codes and "separation_missing:subject.current_sensor" in codes


def test_a_case_that_does_not_verify_makes_the_pair_undetermined():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    bad = dict(s.cases[0], kappa="1/4")
    sha = s.world.context.add_case(bad)
    s.world.context.register_declaration(dict(s.declaration, version=2, cases=sorted(s.declaration["cases"] + [sha])), s.kernel.last_seq)
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "undetermined")
    assert "case_unverifiable" in codes


def test_a_tampered_case_payload_does_not_verify():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    case = s.cases[1]
    entry = dict(case["payloads"][0], b64=W.b64(b"CW3|R|ID=7C41D9|garbage\r\n"))
    bad = dict(case, payloads=[entry] + case["payloads"][1:])
    sha = s.world.context.add_case(bad)
    s.world.context.register_declaration(dict(s.declaration, version=2, cases=sorted(s.declaration["cases"] + [sha])), s.kernel.last_seq)
    assert "case_unverifiable" in _assess(s, instant)[2]


def test_the_latest_declaration_version_registered_by_the_horizon_is_in_force():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    horizon = s.kernel.last_seq
    s.world.context.register_declaration(dict(s.declaration, version=2, shared_elements=["voltage_sense"]), horizon + 1000)
    assert W.ask(s, instant, upto_seq=horizon)[1].corroborates                      # version 2 is not yet registered
    with pytest.raises(ValueError):                                                  # one content per version number
        s.world.context.register_declaration(dict(s.declaration, calibration_lineage=[]), 2)


# --------------------------------------------------------------------------- expiry (S-8)

def _expired(**changes):
    s = W.scenario()
    instant, t_r = _query(s)
    W.extend(s, 30, **changes(s, instant) if callable(changes) else changes)
    return s, instant


def test_a_restart_expires_the_cases():
    s = W.scenario()
    instant, _ = _query(s)
    hello = {"role": "subject", "received_at": s.delivered_to + timedelta(minutes=2), "payload": s.inst.hello(s.delivered_to + timedelta(minutes=2), rr=1)}
    W.extend(s, 30, extra=[hello])
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "asserted")
    assert all(v.startswith("not_in_force:S-8:restart") for _, v in a.cases)


def test_a_firmware_change_expires_the_cases():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30, subject=lambda p: dict(p, payload=W.rewrite_frame(p["payload"], header=lambda h: dict(h, FV="20001"))))
    _, a, _ = _assess(s, instant)
    _inadmissible(a, "asserted")
    assert all(v == "not_in_force:S-8:firmware_change" for _, v in a.cases)


def test_a_frame_gap_expires_the_cases():
    s = W.scenario()
    instant, _ = _query(s)
    first = []

    def drop_first(p):
        if not first:
            first.append(p)
            return None
        return p
    W.extend(s, 30, subject=drop_first)
    assert all(v == "not_in_force:S-8:restart" for _, v in _assess(s, instant)[1].cases)


def test_a_sequence_wrap_is_not_a_restart_but_a_reset_sequence_is():
    for before, expect_in_force in ((65535, True), (41, False)):
        s = W.scenario()
        instant, _ = _query(s)
        seen = []

        def renumber(p):
            seen.append(p)
            sq = before if len(seen) == 1 else 0 if len(seen) == 2 else len(seen) - 2
            return dict(p, payload=W.rewrite_frame(p["payload"], header=lambda h: dict(h, SQ=str(sq))))
        W.extend(s, 30, subject=renumber)
        a = W.ask(s, instant)[1]
        assert a.corroborates is expect_in_force, (before, a.codes, a.cases)


def test_a_meter_device_swap_expires_the_cases():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30, reference=lambda p: W.with_meter(p, dev="RM-00419"))
    _, a, _ = _assess(s, instant)
    _inadmissible(a, "asserted")
    assert all(v == "not_in_force:S-8:device_change" for _, v in a.cases)


def test_a_meter_reboot_expires_the_cases():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30, reference=lambda p: W.with_meter(p, boot=2))
    assert all(v == "not_in_force:S-8:restart" for _, v in _assess(s, instant)[1].cases)


def test_a_new_meter_mapping_revision_expires_the_cases():
    s = W.scenario()
    instant, _ = _query(s)
    s.kernel.revoke_mapping(s.world.mapping_ids[(s.meter_source, "1", 1)], actor="operator", rationale="recalibrated")
    B.approve(s.world, s.meter_source, "rm1", ["RM-00417"], actor=B.METER_ACTOR, cases=B.meter_bench_cases("RM-00417"),
              rationale="revision 2", revision=2)
    W.extend(s, 30)
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "undetermined")                        # revision 2's lineage is not declared yet, and no case is in force
    assert "lineage_undeclared" in codes and "separation_missing:reference.current_sensor" in codes
    assert all(v == "not_in_force:S-8:mapping_change" for _, v in a.cases)


def test_cases_older_than_thirty_days_are_not_in_force():
    s = W.scenario()
    instant, _ = _query(s)
    W.extend(s, 30)
    shifted = []
    for c in s.cases:
        periods = {n: [W.iso(W.B._at(a) - timedelta(days=31)), W.iso(W.B._at(b) - timedelta(days=31))] for n, (a, b) in c["periods"].items()}
        shifted.append(s.world.context.add_case(dict(c, periods=periods)))
    s.world.context.register_declaration(dict(s.declaration, version=2, cases=sorted(shifted)), s.kernel.last_seq)
    _, a, _ = _assess(s, instant)
    assert all(v == "not_in_force:S-8:age" for _, v in a.cases)


# --------------------------------------------------------------------------- adapters, targets, calibration (R-2, R-3)

def test_an_rm1_parser_importing_cw3_helpers_is_a_shared_adapter():
    s = W.scenario(meter_template="rm1_cw3_helpers")
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "shared_lineage")
    assert "adapter_shared" in codes


def test_adapter_identity_and_import_checks():
    adapters = B.adapters()
    view_kernel = B.empty_world().kernel

    def proposal(ref):
        from guppi.corroboration.evidence import Proposal
        adapter = adapters[ref]
        return Proposal(1, "x", {"targets": []}, module_sha256(adapter), adapter_identity(adapter), "a")
    cw3, rm1 = proposal("cw3@1"), proposal("rm1@1")
    assert adapters_shared(cw3, rm1) == []
    assert ("I-2", "adapter_shared") in adapters_shared(cw3, proposal("cw3-class-as-meter@1"))
    assert ("I-3", "adapter_shared") in adapters_shared(cw3, proposal("rm1-cw3-helpers@1"))
    assert adapters_shared(cw3, proposal("cw3-as-meter@1")) == []          # copied code is the declared mode adapter_code_copied
    view_kernel.close()


def test_lineage_naming_the_partner_is_circular_calibration():
    lineage = [{"source_id": B.SUBJECT_SOURCE, "schema_version": "2", "revision": 1, "names": ["rm1-7c41d9"], "lineage": "fitted"},
               {"source_id": "rm1-7c41d9", "schema_version": "1", "revision": 1, "names": [], "lineage": "bench"}]
    s = W.scenario(lineage=lineage)
    instant, _ = _query(s)
    W.extend(s, 30)
    _, a, codes = _assess(s, instant)
    _inadmissible(a, "shared_lineage")
    assert "circular_calibration" in codes


def test_lineage_naming_the_partner_device_is_circular_calibration():
    lineage = [{"source_id": B.SUBJECT_SOURCE, "schema_version": "2", "revision": 1, "names": [], "lineage": "bench"},
               {"source_id": "rm1-7c41d9", "schema_version": "1", "revision": 1, "names": ["7c41d9"], "lineage": "against the CW-3"}]
    s = W.scenario(lineage=lineage)
    instant, _ = _query(s)
    W.extend(s, 30)
    assert "circular_calibration" in _assess(s, instant)[2]


def test_an_approval_case_equal_to_a_partner_raw_is_circular_calibration():
    s = W.scenario()
    instant, _ = _query(s)
    bench = B.cw3_bench_cases(B.D1, "2")[0]
    W.extend(s, 30, extra=[{"role": "reference", "received_at": s.delivered_to + timedelta(minutes=1), "payload": bench.payload}])
    assert "circular_calibration" in _assess(s, instant)[2]


def test_the_same_actor_on_both_approvals_withholds_corroboration():
    s = W.scenario(same_actor=True)
    instant, _ = _query(s)
    W.extend(s, 30)
    result, a, codes = _assess(s, instant)
    assert a.outcome is Outcome.CONSISTENT and codes == {"residual_occurred:same_actor"} and not a.corroborates
    assert result.standing is Standing.UNCORROBORATED


def test_payload_sharing_and_target_sharing_are_detected():
    s = W.scenario()
    instant, t_r = _query(s)
    W.extend(s, 30)
    view = EvidenceView(s.kernel, upto_seq=s.kernel.last_seq, now=s.delivered_to)
    _, a = W.ask(s, instant)
    subj, ref = a.subject, a.reference
    kw = dict(resource_id=s.resource, subject_mapping=view.proposal(subj.mapping_id), reference_mapping=view.proposal(ref.mapping_id),
              subject_device=B.D1, reference_device="RM-00417", t_s=instant, t_r=t_r)
    level, failing, _ = assess_independence(view, s.context(), subject=subj, reference=replace(ref, payload_sha256=subj.payload_sha256), **kw)
    assert ("I-8", "payload_shared") in failing and level == "shared_lineage"
    shared = replace(view.proposal(ref.mapping_id), mapping=dict(view.proposal(ref.mapping_id).mapping,
                     targets=view.proposal(ref.mapping_id).mapping["targets"] + [dict(view.proposal(ref.mapping_id).mapping["targets"][0], property="current_a")]))
    level, failing, _ = assess_independence(view, s.context(), subject=subj, reference=ref, **dict(kw, reference_mapping=shared))
    assert ("I-4", "target_shared") in failing
    same = assess_independence(view, s.context(), subject=subj, reference=replace(ref, source_id=subj.source_id), **kw)
    assert same[:2] == ("same_source", [("I-1", "same_source")])


def test_levels_take_the_weakest():
    from guppi.corroboration.independence import level
    assert level([]) == "evidenced"
    assert level(["separation_missing:subject.current_sensor", "lineage_undeclared"]) == "undetermined"
    assert level(["lineage_undeclared", "values_derived"]) == "shared_lineage"
    assert level(["values_derived", "common_response_failed"]) == "different_measurand"
    assert level(["common_response_failed", "same_source"]) == "same_source"
    assert P.LEVELS.index("asserted") > P.LEVELS.index("undetermined")
    assert Fraction(1) == 1
