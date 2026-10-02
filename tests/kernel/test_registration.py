"""Requirement 1: register two known sources - and prove the path is the same one any source must take."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from guppi.kernel import (
    ConformanceCase, ConformanceFailure, EvidenceKernel, ExpectedObservation, GovernanceError, PropertySpec, ResourceSpec,
    SourceMapping, TargetSpec,
)
from synthetic import T0, thermostat_case, thermostat_mapping, thermostat_payload, zone_spec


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
    assert all(a["body"]["rationale"] and a["body"]["cases_sha256"] and a["body"]["case_count"] == 1 for a in approvals)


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
        world.kernel.approve_mapping(mapping_id, actor="operator", rationale="  ", cases=[thermostat_case(world.ids)])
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
        k.approve_mapping(duplicate, actor="operator", rationale="x", cases=[thermostat_case(world.ids)])
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="replacing it")
    k.approve_mapping(duplicate, actor="operator", rationale="x", cases=[thermostat_case(world.ids)])
    assert k.mapping_status(duplicate) == "approved" and k.mapping_status(world.mapping_ids["s1"]) == "revoked"


def test_revocation_needs_a_rationale_and_is_one_way(world):
    k = world.kernel
    with pytest.raises(GovernanceError):
        k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="")
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="found to be wrong")
    with pytest.raises(GovernanceError, match="already"):
        k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="again")
    with pytest.raises(GovernanceError, match="not 'proposed'"):
        k.approve_mapping(world.mapping_ids["s1"], actor="operator", rationale="resurrect", cases=[thermostat_case(world.ids)])


def test_approving_an_unknown_mapping_is_refused(world):
    with pytest.raises(GovernanceError, match="no mapping"):
        world.kernel.approve_mapping(424242, actor="operator", rationale="x", cases=[thermostat_case(world.ids)])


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
