"""F2 (CENTRAL CHANGE #3): a field's meaning is versioned, bounded in time, validated with stated provenance, and marked
when nothing independent confirms it.

None of this *detects* a silent change of meaning: a schema version and a numeric range say nothing about what a number
means (finding F2).  What it adds is (a) the value exactly as the source reported it, kept beside the interpretation;
(b) explicit revisions and receipt-time validity periods, so that once a change is found by other means the history can
be split and re-derived without editing anything; (c) a record of what each approval rested on; and (d) an
interpretation the operator has not been able to corroborate stays visibly uncertain and authorises nothing.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from fractions import Fraction

import pytest

from guppi.kernel import ConformanceCase, ConformanceFailure, Disposition, GovernanceError, Reason, Status, TargetSpec
from guppi.kernel.contract import dec_value
from synthetic import T0, thermostat_case, thermostat_cases, thermostat_mapping, zone_line, zone_sensor_case, zone_sensor_cases, zone_sensor_mapping


def remap(world, key, **changes):
    """Replace an approved mapping with its next revision (revoke, propose, approve): the only way meaning changes."""
    k = world.kernel
    mapping = {"s1": thermostat_mapping, "s2": zone_sensor_mapping}[key](world.ids)
    cases = changes.pop("cases", None) or {"s1": thermostat_cases, "s2": zone_sensor_cases}[key](world.ids)
    k.revoke_mapping(world.mapping_ids[key], actor="operator", rationale="superseded by a new revision")
    mapping_id = k.propose_mapping(replace(mapping, revision=changes.pop("revision", 2), **changes), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="re-validated", cases=cases)
    world.mapping_ids[key] = mapping_id
    return mapping_id


def flag(world, key, revision=2):
    """The same meaning, now declared not independently checked while the source runs."""
    mapping = {"s1": thermostat_mapping, "s2": zone_sensor_mapping}[key](world.ids)
    targets = {t: replace(spec, requires_corroboration=True) if t == (world.ids.zone, world.ids.temperature) else spec
               for t, spec in mapping.targets.items()}
    return remap(world, key, targets=targets, revision=revision)


def row(world, obs_id):
    keys = ["value", "unit", "reported_value", "reported_unit", "quality", "uncertainties", "mapping_id"]
    r = world.kernel._conn.execute(f"SELECT {', '.join(keys)} FROM observation WHERE obs_id = ?", (obs_id,)).fetchone()
    return dict(zip(keys, r))


# ------------------------------------------------------------------ the source-reported value and its interpretation are kept apart

def test_the_value_as_reported_is_kept_beside_its_interpretation(world):
    (obs,) = world.s2("75.2", "F").observation_ids
    r = row(world, obs)
    assert dec_value(r["value"]) == 24 and r["unit"] == world.ids.canonical_unit        # the mapping's interpretation
    assert dec_value(r["reported_value"]) == Fraction(752, 10) and r["reported_unit"] == "F"   # what the source said


def test_an_invalid_claim_is_kept_as_reported_too(world):
    (obs,) = world.s2("9999", "F").observation_ids
    r = row(world, obs)
    assert r["quality"] == "invalid" and r["value"] == r["reported_value"] and r["reported_unit"] == "F"


# ------------------------------------------------------------------ explicit mapping revisions and validation provenance

def test_a_revision_names_one_meaning_and_is_never_reused(world):
    k = world.kernel
    with pytest.raises(GovernanceError, match="already exists"):
        k.propose_mapping(thermostat_mapping(world.ids), actor="operator")              # revision 1 is the approved one
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="meaning in doubt")
    with pytest.raises(GovernanceError, match="already exists"):
        k.propose_mapping(thermostat_mapping(world.ids), actor="operator")              # not even after revocation
    revised = k.propose_mapping(replace(thermostat_mapping(world.ids), revision=2), actor="operator")
    assert k.mapping_status(revised) == "proposed"


@pytest.mark.parametrize("provenance", ["", "   "])
def test_approval_requires_the_provenance_of_the_independent_values(world, provenance):
    k = world.kernel
    mapping_id = k.propose_mapping(replace(thermostat_mapping(world.ids), revision=2), actor="operator")
    events_before = len(k.events())
    with pytest.raises(GovernanceError, match="provenance"):
        k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[replace(c, provenance=provenance) for c in thermostat_cases(world.ids)])
    assert k.mapping_status(mapping_id) == "proposed" and len(k.events()) == events_before


def test_an_approval_records_what_it_rested_on(world):
    k = world.kernel
    mapping_id = remap(world, "s2")
    (approval,) = [e["body"] for e in k.events("mapping_approved") if e["body"]["mapping_id"] == mapping_id]
    fahrenheit, celsius, cooler = approval["cases"]
    assert approval["revision"] == 2 and approval["case_count"] == 3
    assert [c["provenance"] for c in approval["cases"]] == [c.provenance for c in zone_sensor_cases(world.ids)]
    assert fahrenheit["expected"] == celsius["expected"] == cooler["expected"] == 1
    assert fahrenheit["received_at_us"] == 1790877600 * 1_000_000 and len(fahrenheit["payload_sha256"]) == 64
    target = f"{world.ids.zone}.{world.ids.temperature}"
    assert approval["coverage"] == {target: {"cases": [0, 1, 2], "values": {"C": ['{"t":"n","v":"43/2"}'],
                                                                         "F": ['{"t":"n","v":"376/5"}', '{"t":"n","v":"68"}']}}}
    (obs,) = world.s2("75.2", "F").observation_ids
    chain = k.explain(obs)
    assert chain.mapping["body"]["mapping"]["revision"] == 2
    assert [a["body"]["cases"][0]["provenance"] for a in chain.approvals if a["kind"] == "mapping_approved"] == [fahrenheit["provenance"]]


def test_a_denied_approval_records_the_cases_it_was_offered(world):
    k = world.kernel
    mapping_id = k.propose_mapping(replace(zone_sensor_mapping(world.ids), revision=2), actor="operator")
    wrong = replace(zone_sensor_case(world.ids), payload=zone_line(T0, "80", "F"))
    with pytest.raises(ConformanceFailure):
        k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[wrong])
    denial = k.events("mapping_approval_denied")[-1]["body"]
    assert denial["cases"][0]["provenance"] == wrong.provenance and denial["failures"]


def test_a_case_that_expects_nothing_establishes_nothing(world):
    k = world.kernel
    mapping_id = k.propose_mapping(replace(zone_sensor_mapping(world.ids), revision=2), actor="operator")
    with pytest.raises(ConformanceFailure, match="establishes nothing"):
        k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[ConformanceCase(b"", T0, (), provenance="nobody")])


def test_conformance_judges_only_what_the_mapping_authorises(world):
    """A narrower revision (here: no fan) is validated on what it maps; the claims it leaves out are not part of its meaning."""
    k, ids = world.kernel, world.ids
    narrow = {t: s for t, s in thermostat_mapping(ids).targets.items() if t != (ids.zone, ids.fan_on)}
    full = thermostat_case(ids)
    mapping_id = remap(world, "s1", targets=narrow, cases=[replace(full, expect=tuple(e for e in full.expect if e.property != ids.fan_on))])
    assert k.mapping_status(mapping_id) == "approved"
    receipt = world.s1()
    rows = [row(world, o) for o in receipt.observation_ids]
    assert sorted(r["quality"] for r in rows) == ["invalid", "valid", "valid"]          # the fan claim is kept, unauthorised


# ------------------------------------------------------------------ validity periods on GUPPI's receipt clock

def test_a_mapping_applies_only_to_payloads_received_within_its_validity_period(world):
    remap(world, "s2", valid_from=T0 - timedelta(hours=1), valid_until=T0 + timedelta(minutes=5))
    inside = world.s2("75.2", "F")
    world.clock.advance(minutes=5)                                      # valid_until is exclusive
    outside = world.s2("75.2", "F")
    assert inside.disposition is Disposition.INTERPRETED
    assert outside.disposition is Disposition.QUARANTINED and outside.reasons == (Reason.OUTSIDE_MAPPING_VALIDITY,)
    assert world.temp().status is Status.KNOWN                          # the earlier reading still stands, the gap is visible
    assert Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE in world.temp().reasons


def test_two_meanings_for_one_schema_version_coexist_only_over_disjoint_periods(world):
    k, cut = world.kernel, T0 + timedelta(minutes=10)
    before = remap(world, "s2", valid_until=cut)
    after = k.propose_mapping(replace(zone_sensor_mapping(world.ids), revision=3, valid_from=cut), actor="operator")
    k.approve_mapping(after, actor="operator", rationale="meaning changed at the cut", cases=zone_sensor_cases(world.ids))
    overlapping = k.propose_mapping(replace(zone_sensor_mapping(world.ids), revision=4, valid_from=cut - timedelta(seconds=1)), actor="operator")
    with pytest.raises(GovernanceError, match="overlapping"):
        k.approve_mapping(overlapping, actor="operator", rationale="x", cases=zone_sensor_cases(world.ids))
    world.clock.set(cut - timedelta(microseconds=1))
    (early,) = world.s2("75.2", "F").observation_ids
    world.clock.set(cut)
    (late,) = world.s2("75.2", "F").observation_ids
    assert (row(world, early)["mapping_id"], row(world, late)["mapping_id"]) == (before, after)


def test_reinterpretation_cannot_apply_a_meaning_outside_its_period(world):
    k = world.kernel
    receipt = world.s2("75.2", "F")
    later = remap(world, "s2", valid_from=T0 + timedelta(minutes=5))
    with pytest.raises(GovernanceError, match="outside"):
        k.reinterpret([receipt.raw_seq], actor="operator", mapping_id=later)


def test_validity_periods_and_revisions_rebuild_identically(world, tmp_path):
    cut = T0 + timedelta(minutes=10)
    remap(world, "s2", valid_until=cut)
    for minutes in (0, 9, 10, 11):
        world.clock.set(T0 + timedelta(minutes=minutes))
        world.s2("75.2", "F")
    rebuilt = world.kernel.rebuild_into(tmp_path / "rebuilt.db")
    for minutes in (0, 10, 11):
        now = T0 + timedelta(minutes=minutes)
        assert rebuilt.project_all(now=now) == world.kernel.project_all(now=now)
    rebuilt.close()


# ------------------------------------------------------------------ an uncorroborated interpretation is explicit and authorises nothing

def test_an_uncorroborated_meaning_is_reported_but_is_never_actionable(world):
    flag(world, "s2")
    (obs,) = world.s2("75.2", "F").observation_ids
    assert json.loads(row(world, obs)["uncertainties"]) == ["meaning_uncorroborated"]
    p = world.temp()
    assert p.status is Status.KNOWN and p.estimate == 24                # the source's report is not hidden...
    assert p.uncertainties == (Reason.MEANING_UNCORROBORATED,) and not p.actionable   # ...but it authorises nothing


def test_an_agreeing_source_whose_meaning_is_not_in_question_corroborates_it(world):
    flag(world, "s2")
    world.s2("75.2", "F")                                               # 24.0
    world.s1()                                                          # 24.5, unflagged
    p = world.temp()
    assert p.status is Status.KNOWN and p.agreeing_sources == 2 and p.actionable
    assert Reason.MEANING_UNCORROBORATED not in p.uncertainties


def test_two_uncorroborated_sources_agreeing_do_not_corroborate_each_other(world):
    flag(world, "s1")
    flag(world, "s2")
    world.s2("75.2", "F")
    world.s1()
    p = world.temp()
    assert p.status is Status.KNOWN and p.agreeing_sources == 2
    assert Reason.MEANING_UNCORROBORATED in p.uncertainties and not p.actionable


def test_an_uncorroborated_source_that_disagrees_still_contradicts(world):
    flag(world, "s2")
    world.s1()                                                          # 24.5
    world.s2("86", "F")                                                 # 30.0: in range, and perhaps it means something else
    p = world.temp()
    assert p.status is Status.DISPUTED and not p.actionable


def test_the_mark_is_part_of_the_approved_meaning_not_a_property_of_the_payload(world):
    flag(world, "s2")
    mapping, _ = world.kernel._mapping(world.mapping_ids["s2"])
    assert mapping.targets[(world.ids.zone, world.ids.temperature)] == replace(
        zone_sensor_mapping(world.ids).targets[(world.ids.zone, world.ids.temperature)], requires_corroboration=True)
    with pytest.raises(ValueError):
        TargetSpec(requires_corroboration="yes")


def test_LIMIT_a_meaning_can_be_approved_for_a_period_using_evidence_from_outside_it(world):
    """Review item 4.  Conformance validates *what* a mapping means; nothing yet establishes *when* that meaning held.  Here the
    only evidence was received a day before the period it is approved for, and approval succeeds.  The report proposes a
    separate validity attestation; until that is approved, this test pins today's behaviour (and that it is at least visible)."""
    k, start = world.kernel, T0 + timedelta(days=1)
    mapping_id = remap(world, "s2", valid_from=start)
    assert k.mapping_status(mapping_id) == "approved"
    (approval,) = [e["body"] for e in k.events("mapping_approved") if e["body"]["mapping_id"] == mapping_id]
    assert all(case["received_at_us"] < start.timestamp() * 1_000_000 for case in approval["cases"])
