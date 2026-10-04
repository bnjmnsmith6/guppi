"""B-F2-5: relevant, unresolved contradictions deny what the kernel still serves, and nothing else.

The first slice pinned a limit (``test_LIMIT_B_F2_5_contradicted_current_and_voltage_still_support_an_actionable_projection``):
the expectation layer only reads, so the kernel keeps serving a contradicted sample's voltage and current KNOWN and actionable.
That test still passes (the kernel is unchanged).  These tests show the gate closes it, for both inputs, and only where the
contradiction is relevant.
"""
from __future__ import annotations

from datetime import timedelta

import bf25_support as B
import exp02_support as E
from guppi.eligibility import Denial, assessment_ref, gate, gate_all
from guppi.expectations import Outcome, observation_key
from guppi.kernel import Status


def codes(e):
    return sorted(c.value for c in e.codes)


def test_B_F2_5_LIMIT_closed_the_contradicted_samples_voltage_and_current_are_not_eligible(documented):
    """Reproduce the limit exactly as the kernel LIMIT test selects it, then gate the same projections."""
    world, receipts, _ = documented
    k = world.kernel
    assessments = E.assess(k)
    served = []
    for a in (a for a in assessments if a.outcome is Outcome.CONTRADICTED):
        for name in ("V", "I"):
            ref = next(i for i in a.inputs if i.name == name)
            now = ref.received_at + timedelta(seconds=1)
            p = k.project(ref.resource_id, ref.property, now=now)
            if ref.obs_id in p.supporting:
                served.append((a, ref, now, p))
    frame_of = {r.raw_seq: n for n, r in receipts.items()}
    assert sorted((frame_of[ref.raw_seq], ref.property) for _, ref, _, _ in served) == [(32, B.CURRENT), (32, B.VOLTAGE)]
    for a, ref, now, p in served:
        assert p.status is Status.KNOWN and p.actionable                           # the limit: the kernel serves it
        e = gate(k, ref.resource_id, ref.property, now=now, plan=B.PLAN)
        assert e.kernel_actionable and not e.eligible                              # the gate does not
        assert codes(e) == ["contradicted"]                                        # its own and earlier ones of the same lineage
        key = tuple(observation_key(ref))
        own = [f for f in e.findings if f.implicated == key]
        assert len(own) == 1 and own[0].basis == key                               # the served observation itself is implicated
        assert own[0].assessment == assessment_ref(a)["id"]                         # by the contradicted assessment, by reference
        used = {x["id"]: x for x in e.assessments}[own[0].assessment]
        assert (used["expectation_id"], used["expectation_version"], used["outcome"]) == (B.PCT.expectation_id, 1, "contradicted")
        assert all(f.basis == key for f in e.findings)


def test_B_F2_5_a_newer_sample_under_the_same_meaning_does_not_resolve_a_contradiction(documented):
    """Every later answer under the mapping a contradiction implicates stays denied; answers before the change stay eligible."""
    k = documented[0].kernel
    for n in (30, 31, 32, 33, 34, 35):
        for prop in (B.VOLTAGE, B.CURRENT):
            e = gate(k, E.D1, prop, now=B.received(n), plan=B.PLAN)
            assert e.kernel_actionable and Denial.CONTRADICTED in e.codes, (n, prop, codes(e))
    for n in (17, 19, 20, 26, 28):
        for prop in (B.VOLTAGE, B.CURRENT):
            e = gate(k, E.D1, prop, now=B.received(n), plan=B.PLAN)
            assert e.kernel_actionable and e.eligible, (n, prop, codes(e))


def test_B_F2_5_contradictions_deny_at_the_moment_of_receipt_when_meanings_were_approved_first(online):
    """In real time: meanings approved before the traffic, the gate asked at each frame's receipt, at the horizon right after it."""
    world, _, horizon = online
    k = world.kernel
    for n in (30, 31, 32, 33, 34, 35):
        e = gate(k, E.D1, B.VOLTAGE, now=B.received(n), plan=B.PLAN, upto_seq=horizon[n])
        assert e.upto_seq == horizon[n] and e.kernel_actionable and Denial.CONTRADICTED in e.codes, (n, codes(e))
    for n in (17, 19, 20, 26, 28):
        e = gate(k, E.D1, B.VOLTAGE, now=B.received(n), plan=B.PLAN, upto_seq=horizon[n])
        assert e.eligible, (n, codes(e))


def test_B_F2_5_the_same_question_at_two_knowledge_horizons(split):
    """Before the operator's split the frame-32 voltage is denied by the contradiction; after it, the recorded reinterpretation
    (watts from frame 31) is the only thing that resolves it.  Each answer uses its own horizon's assessments, never both."""
    world, _, _, believed_at = split
    k = world.kernel
    before = gate(k, E.D1, B.VOLTAGE, now=B.received(32), plan=B.PLAN, upto_seq=believed_at)
    after = gate(k, E.D1, B.VOLTAGE, now=B.received(32), plan=B.PLAN)
    assert before.upto_seq == believed_at < after.upto_seq == k.last_seq
    assert codes(before) == ["contradicted"] and {b["mapping_revision"] for b in before.basis} == {1}
    assert after.eligible and {b["mapping_revision"] for b in after.basis} == {4}
    assert {a["upto_seq"] for a in before.assessments} == {believed_at} and {a["upto_seq"] for a in after.assessments} == {k.last_seq}
    assert {a["expectation_id"] for a in after.assessments} == {B.W.expectation_id}
    assert {a["outcome"] for a in after.assessments} == {"consistent"}


def test_B_F2_5_no_global_denial(documented, split):
    """An anomaly on one target never denies another: not the other compressor, not a property no applied expectation reads."""
    for world in (documented[0], split[0]):
        k = world.kernel
        for n in (17, 30, 32, 35):
            for e in gate_all(k, now=B.received(n), plan=B.PLAN):
                if e.resource_id == E.D1 and e.property in (B.POWER_PCT, B.POWER_W, B.VOLTAGE, B.CURRENT):
                    continue                                                 # the targets the law reads, on the anomalous device
                assert not e.codes & {Denial.CONTRADICTED, Denial.REQUIRED_ASSESSMENT_MISSING, Denial.REQUIRED_ASSESSMENT_UNEVALUABLE}, \
                    (n, e.resource_id, e.property, codes(e))
                if e.property not in (B.POWER_PCT, B.POWER_W):              # power is marked requires_corroboration on both devices
                    assert e.eligible == e.kernel_actionable, (n, e.resource_id, e.property, codes(e))
                if e.resource_id == E.D1:
                    assert e.entries == ()                                   # no applied expectation reads it


def test_B_F2_5_a_contradiction_on_one_compressor_changes_nothing_on_the_other():
    """A synthetic frame from 2E90B4 whose real power (2925 W) exceeds V x I (1200 VA) by far: 2E90B4's voltage is denied; every answer about
    7C41D9 keeps its eligibility and its reasons."""
    world, _, _ = E.documented_world()
    k = world.kernel
    at = E.S.RECEIVED[35] + timedelta(minutes=50)
    asked = at + timedelta(seconds=1)
    before = {(e.resource_id, e.property): (e.eligible, e.findings) for e in gate_all(k, now=asked, plan=B.PLAN) if e.resource_id == E.D1}
    frame = E.r_frame([(1, [("RS", "2"), ("PWR", "117"), ("IC", "500"), ("VL", "2400"), ("TD", "180"), ("TS", "90")])], at,
                      device="2E90B4", fv="10401", sq=1999)
    E.deliver(world, [frame])
    after = gate_all(k, now=asked, plan=B.PLAN)
    d2v = next(e for e in after if (e.resource_id, e.property) == (E.D2, B.VOLTAGE))
    assert d2v.kernel_actionable and codes(d2v) == ["contradicted"]
    assert {(e.resource_id, e.property): (e.eligible, e.findings) for e in after if e.resource_id == E.D1} == before


SAMPLE = [("RS", "2"), ("PWR", "75"), ("IC", "923"), ("VL", "2387"), ("TD", "183"), ("TS", "90")]   # frame 1's first sample: consistent


def test_B_F2_5_a_report_under_another_of_the_sources_mappings_does_not_resolve_a_contradiction():
    """7C41D9 sends a firmware-1 frame after the silent change (interpreted under the firmware-1 mapping, not the contradicted
    one).  A contradiction cannot tell a changed meaning from a faulty sensor, so its voltage and current stay denied."""
    world, _, ids = E.documented_world()
    at = E.S.RECEIVED[35] + timedelta(minutes=50)
    E.deliver(world, [E.r_frame([(1, SAMPLE)], at, fv="10302", sq=3100)])
    for prop in (B.VOLTAGE, B.CURRENT):
        e = gate(world.kernel, E.D1, prop, now=at + timedelta(seconds=1), plan=B.PLAN)
        assert e.kernel_actionable and Denial.CONTRADICTED in e.codes, (prop, codes(e))
        assert {b["mapping_id"] for b in e.basis} == {ids["1"]}
        assert all(f"mapping {ids['2']} " in f.detail for f in e.findings if f.code is Denial.CONTRADICTED)   # firmware 2's


def _reapprove_firmware_2(world, receipts, ids, *, reinterpret):
    """Revoke the firmware-2 mapping and approve the identical meaning as revision 2 (Milestone A's governance path), optionally
    re-deriving the old firmware-2 traffic under it.  Returns the new mapping id."""
    k = world.kernel
    k.revoke_mapping(ids["2"], actor="operator", rationale="re-issued unchanged (test)")
    mapping = E.cw3.mapping("2", E.S.DEVICES_BY_VERSION["2"], omit=E.S.UNVALIDATED["2"], codes=E.S.EVIDENCED_STATE_CODES["2"], revision=2)
    new_id = k.propose_mapping(mapping, actor="operator")
    k.approve_mapping(new_id, actor="operator", rationale="the same meaning, re-issued", cases=[E.S.conformance_case(19, "2")])
    if reinterpret:
        v2 = [n for n in sorted(receipts) if E.cw3.CompressorMonitorAdapter().declared_version(E.S.PAYLOAD[n]) == "2"]
        k.reinterpret([receipts[n].raw_seq for n in v2], actor="operator", mapping_id=new_id)
    return new_id


def test_B_F2_5_reissuing_the_same_meaning_and_rederiving_the_history_keeps_the_contradiction():
    world, receipts, ids = E.documented_world()
    new_id = _reapprove_firmware_2(world, receipts, ids, reinterpret=True)
    at = E.S.RECEIVED[35] + timedelta(minutes=50)
    E.deliver(world, [E.r_frame([(1, SAMPLE)], at, sq=3101)])
    e = gate(world.kernel, E.D1, B.VOLTAGE, now=at + timedelta(seconds=1), plan=B.PLAN)
    assert {b["mapping_id"] for b in e.basis} == {new_id} and Denial.CONTRADICTED in e.codes, codes(e)


def test_B_F2_5_a_revocation_resolves_a_contradiction_by_governance_not_by_evidence():
    """Revoking the contradicted meaning (and re-issuing it without re-deriving the history) makes its observations inadmissible,
    so the gate no longer sees the contradiction.  That is a recorded operator act the gate trusts, like every governance act
    until Milestone D (docs/experiments/02-eligibility-gate.md, Limits); this test pins it so a change is visible."""
    world, receipts, ids = E.documented_world()
    new_id = _reapprove_firmware_2(world, receipts, ids, reinterpret=False)
    at = E.S.RECEIVED[35] + timedelta(minutes=50)
    E.deliver(world, [E.r_frame([(1, SAMPLE)], at, sq=3102)])
    e = gate(world.kernel, E.D1, B.VOLTAGE, now=at + timedelta(seconds=1), plan=B.PLAN)
    assert {b["mapping_id"] for b in e.basis} == {new_id} and e.eligible, codes(e)


def test_B_F2_5_a_contradiction_of_one_source_does_not_deny_another_sources_answer(world):
    """Milestone A's thermostat world, with a synthetic bound applied to the zone temperature: the zone sensor's 30 degC is
    contradicted.  Once it has expired, the thermostat's own 24.5 degC answer is eligible; the thermostat's later 30 degC is not."""
    from guppi.eligibility import AssessmentPlan, PlanEntry
    plan = AssessmentPlan("thermo-test", 1, (PlanEntry(B.temperature_at_most(world.ids, 25), world.ids.zone, {}),))
    k, t0 = world.kernel, world.clock.now
    world.s2("86", "F")                                                 # 30 degC from the zone sensor: contradicted
    world.clock.set(t0 + timedelta(seconds=700))                        # the zone sensor's report has expired (TTL 600 s)
    world.s1()                                                          # 24.5 degC from the thermostat
    e = gate(k, world.ids.zone, world.ids.temperature, now=world.clock.now, plan=plan)
    assert e.kernel_actionable and e.eligible, codes(e)
    assert e.assessments == ()                                          # the zone sensor's contradiction is not relied on
    world.clock.set(t0 + timedelta(seconds=720))
    world.s1(temp_c=30)
    e = gate(k, world.ids.zone, world.ids.temperature, now=world.clock.now, plan=plan)
    assert e.kernel_actionable and codes(e) == ["contradicted"]
