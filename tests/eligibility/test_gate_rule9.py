"""B-F2-5, owner decision 10: a rule-9 lift is denied unconditionally.

Milestone A's projection rule 9 drops ``meaning_uncorroborated`` (and ``value_not_validated``) from an answer when another
agreeing source carrying neither mark supports it, and the answer becomes actionable.  That source's independence is only a
different ``source_id``.  The gate reads the mark on each *supporting observation* (its stored codes, from its mapping), so the
lift never reaches eligibility.  The CW-3 fixture contains no rule-9 lift; these synthetic scenarios are the evidence.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from guppi.eligibility import AssessmentPlan, Denial, PlanEntry, Requirement, gate
from guppi.expectations import observation_key
from guppi.expectations.evidence import observations
from guppi.kernel import (
    ConformanceCase, EvidenceKernel, ExpectedObservation, PropertySpec, Reason, ResourceSpec, SourceMapping, Status, TargetSpec,
)
from guppi.kernel.contract import Claim, ParsedPayload
from synthetic import T0, FakeClock, thermostat_cases, thermostat_mapping, zone_sensor_cases, zone_sensor_mapping

NO_PLAN = AssessmentPlan("no-expectations", 1, ())


def flag(world, key):
    """Milestone A's operator act (tests/kernel/test_meaning.py): the same meaning, now declared not independently checked."""
    k = world.kernel
    mapping = {"s1": thermostat_mapping, "s2": zone_sensor_mapping}[key](world.ids)
    targets = {t: replace(spec, requires_corroboration=True) if t == (world.ids.zone, world.ids.temperature) else spec
               for t, spec in mapping.targets.items()}
    cases = {"s1": thermostat_cases, "s2": zone_sensor_cases}[key](world.ids)
    k.revoke_mapping(world.mapping_ids[key], actor="operator", rationale="superseded by a new revision")
    mapping_id = k.propose_mapping(replace(mapping, revision=2, targets=targets), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="re-validated", cases=cases)
    world.mapping_ids[key] = mapping_id


def temperature(world):
    return gate(world.kernel, world.ids.zone, world.ids.temperature, now=world.clock.now, plan=NO_PLAN)


def key_of(world, obs_id):
    k = world.kernel
    refs = observations(k, world.ids.zone, world.ids.temperature, now=world.clock.now, upto_seq=k.last_seq)
    return tuple(observation_key(next(r for r in refs if r.obs_id == obs_id)))


def test_B_F2_5_a_clean_source_alone_is_eligible(world):
    world.s1()
    assert world.temp().actionable and temperature(world).eligible


def test_B_F2_5_a_rule_9_lift_is_denied_unconditionally(world):
    flag(world, "s2")
    (marked,) = world.s2("75.2", "F").observation_ids                    # 24.0, meaning uncorroborated
    world.s1()                                                          # 24.5, unmarked: rule 9 lifts the mark
    p = world.temp()
    assert p.status is Status.KNOWN and p.agreeing_sources == 2 and p.actionable and Reason.MEANING_UNCORROBORATED not in p.uncertainties
    e = temperature(world)
    assert e.kernel_actionable and not e.eligible and e.codes == {Denial.MEANING_UNCORROBORATED}
    (f,) = e.findings
    assert f.basis == key_of(world, marked)
    assert "lifted for the answer by rule 9" in f.detail and world.ids.s1 in f.detail and world.ids.s2 in f.detail
    assert {b["source_id"] for b in e.basis} == {world.ids.s1, world.ids.s2}


def test_B_F2_5_an_unlifted_mark_is_the_kernels_denial_and_the_gates(world):
    flag(world, "s2")
    world.s2("75.2", "F")
    e = temperature(world)
    assert not e.kernel_actionable and e.codes == {Denial.KERNEL_NOT_ACTIONABLE, Denial.MEANING_UNCORROBORATED}
    assert "the kernel still applies it" in next(f.detail for f in e.findings if f.code is Denial.MEANING_UNCORROBORATED)


def test_B_F2_5_two_marked_sources_are_denied_by_the_kernel_already(world):
    flag(world, "s1")
    flag(world, "s2")
    world.s2("75.2", "F")
    world.s1()
    e = temperature(world)
    assert not e.kernel_actionable and Denial.KERNEL_NOT_ACTIONABLE in e.codes
    assert [f.code for f in e.findings].count(Denial.MEANING_UNCORROBORATED) == 2


# ------------------------------------------------------------------ the other mark rule 9 lifts: an unvalidated value

class ModeAdapter:
    """``mode=<label>;t=<epoch seconds>`` (as in tests/kernel/test_value_validation.py)."""

    def declared_version(self, payload):
        return "1"

    def parse(self, payload):
        kv = dict(part.split("=", 1) for part in payload.decode().split(";"))
        return ParsedPayload([Claim("dev.hvac", "mode", kv["mode"], None, datetime.fromtimestamp(int(kv["t"]), tz=timezone.utc), kv["t"])])


def _frame(mode, at):
    return f"mode={mode};t={int(at.timestamp())}".encode()


def _case(mode):
    return ConformanceCase(_frame(mode, T0), T0, (ExpectedObservation("dev.hvac", "mode", mode, T0),), provenance="observed at the unit (synthetic)")


@pytest.fixture
def modes(db_path):
    k = EvidenceKernel(db_path, FakeClock(T0), {"mode@1": ModeAdapter()})
    k.register_resource(ResourceSpec("dev.hvac", "hvac", "HVAC", {
        "mode": PropertySpec("enum", enum_values=("off", "cool", "heat", "fan"), consequential_values=("cool", "heat"), max_ttl_seconds=60)}),
        actor="op")
    for source, validated in (("m1", ("cool", "heat", "off")), ("m2", ("cool", "heat"))):
        k.register_source(source, "mode source", actor="op")
        mapping_id = k.propose_mapping(SourceMapping(source, "1", "mode@1", {("dev.hvac", "mode"): TargetSpec({})}), actor="op")
        k.approve_mapping(mapping_id, actor="op", rationale="reference observations reproduced", cases=[_case(m) for m in validated])
    return k


def test_B_F2_5_a_rule_9_lift_of_an_unvalidated_value_is_denied_too(modes):
    k = modes
    for source, seconds in (("m2", 1), ("m1", 2)):                      # 'off' was never validated for m2; it was for m1
        at = T0 + timedelta(seconds=seconds)
        k._clock.set(at)
        k.ingest(source, _frame("off", at))
    p = k.project("dev.hvac", "mode", now=k._clock.now)
    assert (p.estimate, p.agreeing_sources, p.actionable) == ("off", 2, True)
    e = gate(k, "dev.hvac", "mode", now=k._clock.now, plan=NO_PLAN)
    assert e.kernel_actionable and e.codes == {Denial.VALUE_NOT_VALIDATED}
    (f,) = e.findings
    assert "source m2" in f.detail and "lifted for the answer by rule 9" in f.detail and "m1" in f.detail


def test_B_F2_5_a_corroboration_claim_does_not_undo_a_rule_9_denial(world):
    """G-2 on the rule-9 path: a check applied by the plan that agrees with both readings, its assessments marked corroborating
    and claiming independence.  The marked observation is still denied."""
    from guppi.eligibility import decide
    from guppi.expectations import Outcome, evaluate
    import bf25_support as B
    flag(world, "s2")
    world.s2("75.2", "F")
    world.s1()
    k = world.kernel
    x = B.temperature_at_most(world.ids, 25)
    plan = AssessmentPlan("thermo-test", 1, (PlanEntry(x, world.ids.zone, {}),), (Requirement(world.ids.zone, world.ids.temperature, frozenset({x.expectation_id})),))
    assessments = evaluate(k, x, resource_id=world.ids.zone, now=world.clock.now)
    assert assessments and all(a.outcome is Outcome.CONSISTENT for a in assessments)
    projection = k.project(world.ids.zone, world.ids.temperature, now=world.clock.now)
    evidence = {r.obs_id: r for r in observations(k, world.ids.zone, world.ids.temperature, now=world.clock.now, upto_seq=k.last_seq)}
    claims = [replace(a, corroborates=True, uncertainties=("independent_source",)) for a in assessments]
    for supplied in (list(assessments), claims):
        e = decide(projection, evidence, supplied, plan)
        assert e.kernel_actionable and e.codes == {Denial.MEANING_UNCORROBORATED}
