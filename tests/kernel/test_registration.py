"""Requirement 1: register two known sources - and prove the path is the same one any source must take."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from guppi.kernel import (
    Claim, ConformanceCase, ConformanceFailure, EvidenceKernel, ExpectedObservation, GovernanceError, ParsedPayload, PropertySpec,
    ResourceSpec, SourceMapping, TargetSpec,
)
from guppi.sources.thermostat import ThermostatAdapter
from guppi.sources.zone_sensor import ZoneSensorAdapter
from synthetic import T0, thermostat_case, thermostat_cases, thermostat_mapping, thermostat_payload, zone_line, zone_sensor_cases, zone_sensor_mapping, zone_spec


def test_both_known_sources_are_approved_through_the_generic_path(world):
    k, ids = world.kernel, world.ids
    assert k.mapping_status(world.mapping_ids["s1"]) == "approved"
    assert k.mapping_status(world.mapping_ids["s2"]) == "approved"
    kinds = [e["kind"] for e in k.events() if e["kind"] != "raw"]
    # one resource, two sources, then propose -> approve for each; no special "known source" event exists
    assert kinds == ["resource_registered", "source_registered", "source_registered",
                     "mapping_proposed", "mapping_approved", "mapping_proposed", "mapping_approved"]
    assert {e["source_id"] for e in k.events("source_registered")} == {ids.s1, ids.s2}


def test_every_governance_event_records_who_and_why(world):
    for event in world.kernel.events():
        if event["kind"] == "raw":
            continue
        assert event["body"].get("actor") == "operator"
    approvals = world.kernel.events("mapping_approved")
    assert all(a["body"]["rationale"] and a["body"]["cases_sha256"] and a["body"]["case_count"] == len(a["body"]["cases"]) >= 1 for a in approvals)
    assert all(set(a["body"]["coverage"]) and all(entry["cases"] for entry in a["body"]["coverage"].values()) for a in approvals)


def test_identity_comes_before_meaning(db_path, clock, ids):
    k = EvidenceKernel(db_path, clock, {})
    with pytest.raises(GovernanceError, match="not registered"):
        k.propose_mapping(thermostat_mapping(ids), actor="operator")


def test_resource_and_source_registration_is_idempotent_but_identity_is_immutable(world):
    k, ids = world.kernel, world.ids
    first = k.events("resource_registered")[0]["seq"]
    assert k.register_resource(zone_spec(ids), actor="operator") == first
    assert len(k.events("resource_registered")) == 1
    different = ResourceSpec(ids.zone, ids.resource_type, "Renamed", zone_spec(ids).properties)
    with pytest.raises(GovernanceError, match="immutable"):
        k.register_resource(different, actor="operator")
    with pytest.raises(GovernanceError):
        k.register_source(ids.s1, "a different description", actor="operator")


def test_registration_needs_an_actor(world):
    with pytest.raises(GovernanceError):
        world.kernel.register_source("another", "desc", actor="  ")


@pytest.mark.parametrize("mutate, message", [
    (lambda m, ids: SourceMapping(m.source_id, m.schema_version, "no-such-adapter", m.targets), "no adapter installed"),
    (lambda m, ids: SourceMapping(m.source_id, m.schema_version, m.adapter_ref, {("nowhere", "x"): TargetSpec({"u": (1, 0)})}), "not a declared"),
    (lambda m, ids: SourceMapping(m.source_id, m.schema_version, m.adapter_ref, {(ids.zone, "undeclared"): TargetSpec({"u": (1, 0)})}), "not a declared"),
    (lambda m, ids: SourceMapping(m.source_id, m.schema_version, m.adapter_ref, {(ids.zone, ids.temperature): TargetSpec({"Cel": (1, 0)}, ttl_seconds=601)}), "only shorten"),
    (lambda m, ids: SourceMapping(m.source_id, m.schema_version, m.adapter_ref, {(ids.zone, ids.temperature): TargetSpec({})}), "must declare its accepted units"),
    (lambda m, ids: SourceMapping(m.source_id, m.schema_version, m.adapter_ref, {(ids.zone, ids.fan_on): TargetSpec({"x": (1, 0)})}), "only numeric targets"),
])
def test_malformed_mappings_are_refused_at_proposal(world, mutate, message):
    with pytest.raises(GovernanceError, match=message):
        world.kernel.propose_mapping(mutate(thermostat_mapping(world.ids), world.ids), actor="operator")


def _fresh_proposal(world):
    """A second, not-yet-approved mapping for the thermostat source (same schema version, next revision)."""
    return world.kernel.propose_mapping(replace(thermostat_mapping(world.ids), revision=2), actor="operator")


def test_approval_requires_actor_rationale_and_at_least_one_case(world):
    mapping_id = _fresh_proposal(world)
    with pytest.raises(GovernanceError):
        world.kernel.approve_mapping(mapping_id, actor="operator", rationale="  ", cases=thermostat_cases(world.ids))
    with pytest.raises(GovernanceError, match="at least one conformance case"):
        world.kernel.approve_mapping(mapping_id, actor="operator", rationale="because", cases=[])
    assert world.kernel.mapping_status(mapping_id) == "proposed"


def test_a_mapping_that_does_not_reproduce_known_values_is_denied_and_the_denial_is_recorded(world):
    k, ids = world.kernel, world.ids
    mapping_id = _fresh_proposal(world)
    wrong = ConformanceCase(thermostat_payload(T0), T0, (ExpectedObservation(ids.zone, ids.temperature, Fraction(25), T0),), provenance="reference thermometer (synthetic)")
    with pytest.raises(ConformanceFailure) as failure:
        k.approve_mapping(mapping_id, actor="operator", rationale="trust me", cases=[wrong])
    assert any("expected" in f for f in failure.value.failures)
    assert k.mapping_status(mapping_id) == "proposed"
    denial = k.events("mapping_approval_denied")[-1]["body"]
    assert denial["mapping_id"] == mapping_id and denial["failures"] and denial["actor"] == "operator"


@pytest.mark.parametrize("payload, why", [
    (thermostat_payload(T0, fw="2"), "declares version"),
    (thermostat_payload(T0, temp_c=9999), "invalid"),
    (b"not even json", "declares version"),
])
def test_conformance_cases_that_the_mapping_cannot_honour_are_failures(world, payload, why):
    case = ConformanceCase(payload, T0, (ExpectedObservation(world.ids.zone, world.ids.temperature, Fraction(49, 2), T0),), provenance="reference thermometer (synthetic)")
    mapping_id = _fresh_proposal(world)
    with pytest.raises(ConformanceFailure) as failure:
        world.kernel.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[case])
    assert why in "; ".join(failure.value.failures)


def test_only_one_approved_mapping_per_source_and_schema_version(world):
    k = world.kernel
    duplicate = _fresh_proposal(world)
    with pytest.raises(GovernanceError, match="already approved"):
        k.approve_mapping(duplicate, actor="operator", rationale="x", cases=thermostat_cases(world.ids))
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="replacing it")
    k.approve_mapping(duplicate, actor="operator", rationale="x", cases=thermostat_cases(world.ids))
    assert k.mapping_status(duplicate) == "approved" and k.mapping_status(world.mapping_ids["s1"]) == "revoked"


def test_revocation_needs_a_rationale_and_is_one_way(world):
    k = world.kernel
    with pytest.raises(GovernanceError):
        k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="")
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="found to be wrong")
    with pytest.raises(GovernanceError, match="already"):
        k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="again")
    with pytest.raises(GovernanceError, match="not 'proposed'"):
        k.approve_mapping(world.mapping_ids["s1"], actor="operator", rationale="resurrect", cases=thermostat_cases(world.ids))


def test_approving_an_unknown_mapping_is_refused(world):
    with pytest.raises(GovernanceError, match="no mapping"):
        world.kernel.approve_mapping(424242, actor="operator", rationale="x", cases=thermostat_cases(world.ids))


def test_property_specs_are_declared_data_not_kernel_knowledge(db_path, clock):
    """A brand-new kind of resource needs no kernel support: it is just another declaration."""
    k = EvidenceKernel(db_path, clock, {})
    seq = k.register_resource(ResourceSpec("anything.at.all", "whatever", "Anything", {
        "x": PropertySpec("enum", enum_values=("a", "b")), "y": PropertySpec("number", "furlongs", lo=0, hi=10)}), actor="operator")
    assert seq == 1 and k.verify_chain() is None


# ------------------------------------------------------------------ LIMITS pinned for review (proposals in the report, not implemented)

def test_LIMIT_a_registered_resource_cannot_gain_a_property(world):
    """Review item 3.  Resource specs are immutable, so a household device that gains a sensor needs a new resource identity
    today.  The report proposes append-only resource-schema revisions; until that is approved, this test pins the refusal."""
    k, ids = world.kernel, world.ids
    grown = zone_spec(ids)
    grown = ResourceSpec(grown.resource_id, grown.resource_type, grown.display_name,
                         {**grown.properties, "humidity": PropertySpec("number", "%", lo=0, hi=100, max_ttl_seconds=600)})
    with pytest.raises(GovernanceError, match="immutable"):
        k.register_resource(grown, actor="operator")
    assert len(k.events("resource_registered")) == 1


# ------------------------------------------------------------------ approval must be covered by evidence (review finding 1)

def _gaps(failure):
    return [f for f in failure.value.failures if f.startswith("coverage:")]


def test_a_mapping_cannot_be_approved_on_evidence_for_only_some_of_its_targets(world):
    """The reviewer's case: three authorised properties, independent evidence for one.  Refused, and the refusal says which.
    (The approved revision 1 is revoked first, so nothing but coverage can stand in the way of this approval.)"""
    k, ids = world.kernel, world.ids
    mapping_id = k.propose_mapping(replace(thermostat_mapping(ids), revision=2), actor="operator")
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="replaced")
    only_temperature = ConformanceCase(thermostat_payload(T0, omit=("setpoint_c", "fan_on")), T0,
                                       (ExpectedObservation(ids.zone, ids.temperature, Fraction(49, 2), T0),), provenance="reference thermometer")
    with pytest.raises(ConformanceFailure) as refused:
        k.approve_mapping(mapping_id, actor="operator", rationale="only the temperature was checked", cases=[only_temperature])
    assert sorted(_gaps(refused)) == sorted(f"coverage: {ids.zone}.{p} is not exercised by any case; approving it would establish a meaning nothing checked"
                                            for p in (ids.setpoint, ids.fan_on))
    assert k.mapping_status(mapping_id) == "proposed"
    denial = k.events("mapping_approval_denied")[-1]["body"]
    assert denial["mapping_id"] == mapping_id and _gaps(refused) == [f for f in denial["failures"] if f.startswith("coverage:")]
    assert denial["coverage"][f"{ids.zone}.{ids.setpoint}"] == {"cases": [], "values": {}}
    receipt = world.s1()                                                                     # nothing the refused mapping would have authorised is served
    assert receipt.observation_ids == () and receipt.reasons[0].value == "no_approved_mapping"


def test_coverage_may_be_pooled_across_cases(world):
    k, ids = world.kernel, world.ids
    mapping_id = k.propose_mapping(replace(thermostat_mapping(ids), revision=2), actor="operator")
    full = thermostat_case(ids)
    climate = replace(full, payload=thermostat_payload(T0, omit=("fan_on",)), expect=tuple(e for e in full.expect if e.property != ids.fan_on))
    fan = replace(full, payload=thermostat_payload(T0, omit=("temp_c", "setpoint_c")), expect=tuple(e for e in full.expect if e.property == ids.fan_on))
    fan_running = replace(fan, payload=thermostat_payload(T0, fan_on=True, omit=("temp_c", "setpoint_c")),
                          expect=(ExpectedObservation(ids.zone, ids.fan_on, True, T0),))
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="replaced")
    k.approve_mapping(mapping_id, actor="operator", rationale="three partial cases, together complete", cases=[climate, fan, fan_running])
    assert k.mapping_status(mapping_id) == "approved"


def test_every_accepted_unit_needs_its_own_evidence(world):
    """Each accepted unit is its own declared conversion; approving 'C' on evidence that only ever used 'F' checks nothing about 'C'."""
    k, ids = world.kernel, world.ids
    mapping_id = k.propose_mapping(replace(zone_sensor_mapping(ids), revision=2), actor="operator")
    k.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="replaced")         # only coverage can refuse it now
    fahrenheit_only = [c for c in zone_sensor_cases(ids) if b",F" in c.payload]
    with pytest.raises(ConformanceFailure) as refused:
        k.approve_mapping(mapping_id, actor="operator", rationale="Fahrenheit only", cases=fahrenheit_only)
    assert _gaps(refused) == [f"coverage: {ids.zone}.{ids.temperature} accepts unit 'C' but no case exercises it"]


def test_a_conversion_with_an_offset_needs_two_distinct_readings(world):
    """Found by the implementation review: Fahrenheit converts with an offset, so one reading cannot tell a right conversion from
    a wrong one.  (1, -51.2) maps 75.2 F to 24 C exactly as (5/9, -160/9) does - and maps 32 F to -19.2 C."""
    k, ids = world.kernel, world.ids
    wrong = SourceMapping(ids.s2, "1", ids.adapter2, {(ids.zone, ids.temperature): TargetSpec({"F": (1, Fraction(-256, 5)), "C": (1, 0)}, ttl_seconds=600)},
                          revision=2)
    one_fahrenheit = [c for c in zone_sensor_cases(ids) if c.payload.endswith(b"75.2,F\n") or b",C" in c.payload]
    with pytest.raises(ConformanceFailure) as refused:
        k.approve_mapping(k.propose_mapping(wrong, actor="operator"), actor="operator", rationale="one reading agrees", cases=one_fahrenheit)
    assert _gaps(refused) == [f"coverage: {ids.zone}.{ids.temperature} unit 'F' converts with an offset, so it needs two distinct reported values"]
    with pytest.raises(ConformanceFailure, match="expected"):                               # the second reading exposes it
        k.approve_mapping(k.propose_mapping(replace(wrong, revision=3), actor="operator"), actor="operator", rationale="x",
                          cases=zone_sensor_cases(ids))


def test_a_zero_reading_is_valid_evidence_for_a_conversion_with_an_offset(world):
    """0 F is as informative as any other reading for an offset conversion; only a purely scaled one learns nothing from zero."""
    k, ids = world.kernel, world.ids
    zero = replace(zone_sensor_cases(ids)[0], payload=zone_line(T0, "0", "F"),
                   expect=(ExpectedObservation(ids.zone, ids.temperature, Fraction(-160, 9), T0),))
    mapping_id = k.propose_mapping(replace(zone_sensor_mapping(ids), revision=2), actor="operator")
    k.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="replaced")
    k.approve_mapping(mapping_id, actor="operator", rationale="0 F and 75.2 F", cases=[zero, *zone_sensor_cases(ids)[:2]])
    assert k.mapping_status(mapping_id) == "approved"


def test_every_device_in_a_mapping_needs_its_own_evidence(world):
    """Targets are (resource, property): evidence for the upstairs zone says nothing about the attic, even through the same adapter."""
    k, ids = world.kernel, world.ids
    attic = ResourceSpec("hvac.zone.attic", ids.resource_type, "Attic", {ids.temperature: zone_spec(ids).properties[ids.temperature]})
    k.register_resource(attic, actor="operator")
    k.install_adapter("zs@two-zones", ZoneSensorAdapter(zones={"upstairs": ids.zone, "attic": attic.resource_id}, property=ids.temperature))
    k.register_source("zs-two", "two-zone sensor", actor="operator")
    targets = {**zone_sensor_mapping(ids).targets, (attic.resource_id, ids.temperature): zone_sensor_mapping(ids).targets[(ids.zone, ids.temperature)]}
    mapping_id = k.propose_mapping(SourceMapping("zs-two", "1", "zs@two-zones", targets), actor="operator")
    with pytest.raises(ConformanceFailure) as refused:
        k.approve_mapping(mapping_id, actor="operator", rationale="upstairs checked", cases=zone_sensor_cases(ids))
    assert _gaps(refused) == [f"coverage: hvac.zone.attic.{ids.temperature} is not exercised by any case; approving it would establish a meaning nothing checked"]


class CounterAdapter:
    """A unitless numeric reading ('n=5'), with no unit on the wire."""

    def __init__(self, resource_id: str):
        self.resource_id = resource_id

    def declared_version(self, payload):
        return "1"

    def parse(self, payload):
        return ParsedPayload([Claim(self.resource_id, "cycles", int(payload.decode().split("=")[1]), None, T0, "T0")])


def _counter(world, scale=1):
    k = world.kernel
    k.register_resource(ResourceSpec("dev.counter", "counter", "Counter", {"cycles": PropertySpec("number", None, lo=0, max_ttl_seconds=600)}),
                        actor="operator")
    k.install_adapter("counter@1", CounterAdapter("dev.counter"))
    k.register_source("counter", "a counter", actor="operator")
    return k.propose_mapping(SourceMapping("counter", "1", "counter@1", {("dev.counter", "cycles"): TargetSpec({"": (scale, 0)})}), actor="operator")


def _count_case(n, expect):
    return ConformanceCase(f"n={n}".encode(), T0, (ExpectedObservation("dev.counter", "cycles", expect, T0),), provenance="counted by hand")


def test_a_unitless_reading_covers_its_unitless_conversion(world):
    mapping_id = _counter(world)
    world.kernel.approve_mapping(mapping_id, actor="operator", rationale="hand count", cases=[_count_case(5, 5)])
    assert world.kernel.mapping_status(mapping_id) == "approved"


def test_a_conversion_exercised_only_at_zero_is_not_covered(world):
    """Zero maps to the offset whatever the scale is, so a zero reading checks nothing about the scale.  Here the declared scale is
    wrong by a factor of ten and the zero case cannot tell."""
    mapping_id = _counter(world, scale=10)
    with pytest.raises(ConformanceFailure) as refused:
        world.kernel.approve_mapping(mapping_id, actor="operator", rationale="idle device", cases=[_count_case(0, 0)])
    assert _gaps(refused) == ["coverage: dev.counter.cycles unit '' is exercised only at zero, which checks no scale"]


class ConstantFanAdapter(ThermostatAdapter):
    """A broken decoder: the fan always reads off."""

    def parse(self, payload):
        parsed = ThermostatAdapter.parse(self, payload)
        return ParsedPayload([Claim(c.resource_id, c.property, False, c.unit, c.observed_at, c.observed_at_raw) if c.property == self.fan_on else c
                              for c in parsed.claims], parsed.unmapped)


def test_a_decoder_that_always_reports_one_boolean_state_is_refused(world):
    """What round 3 pinned as a limitation: a decoder that always says the fan is off passed a case where the fan was off.  Both
    states of a boolean now need independent evidence, and the fan-running case exposes it."""
    k, ids = world.kernel, world.ids
    k.install_adapter("constant-fan", ConstantFanAdapter(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint,
                                                         fan_on=ids.fan_on, unit=ids.canonical_unit))
    k.register_source("tstat-broken", "thermostat with a broken fan decoder", actor="operator")
    mapping_id = k.propose_mapping(SourceMapping("tstat-broken", "1", "constant-fan", thermostat_mapping(ids).targets), actor="operator")
    with pytest.raises(ConformanceFailure, match="case 1: expected"):
        k.approve_mapping(mapping_id, actor="operator", rationale="reference readings reproduced", cases=thermostat_cases(ids))
    with pytest.raises(ConformanceFailure, match=f"coverage: {ids.zone}.{ids.fan_on} is boolean and state true is not exercised"):
        k.approve_mapping(mapping_id, actor="operator", rationale="only the fan-off case", cases=[thermostat_case(ids)])
    assert k.mapping_status(mapping_id) == "proposed"


def test_the_false_state_of_a_boolean_needs_evidence_of_its_own(world):
    """The mirror case: evidence only of the fan running does not validate 'not running'."""
    k, ids = world.kernel, world.ids
    k.register_source("tstat-2", "a second thermostat", actor="operator")
    mapping_id = k.propose_mapping(SourceMapping("tstat-2", "1", ids.adapter1, thermostat_mapping(ids).targets), actor="operator")
    with pytest.raises(ConformanceFailure, match=f"coverage: {ids.zone}.{ids.fan_on} is boolean and state false is not exercised"):
        k.approve_mapping(mapping_id, actor="operator", rationale="only the fan-running case", cases=thermostat_cases(ids)[1:])
    assert k.mapping_status(mapping_id) == "proposed"
