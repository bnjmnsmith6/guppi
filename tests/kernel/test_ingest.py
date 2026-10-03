"""Requirement 2: preserve raw observations, timestamps, source identity and provenance - including when the data is bad."""
from __future__ import annotations

import json
from datetime import timedelta
from fractions import Fraction

import pytest

from guppi.kernel import Disposition, EvidenceKernel, Reason, SourceMapping, Status
from guppi.sources.zone_sensor import ZoneSensorAdapter
from synthetic import T0, build_world, iso, thermostat_payload, zone_line, zone_sensor_cases, zone_sensor_mapping


def _rows(kernel, resource_id=None):
    """All typed observations, white-box, ordered by id."""
    cur = kernel._conn.execute("SELECT obs_id, source_id, resource_id, property, value, unit, observed_at_us, observed_at_raw, received_at_us, "
                               "quality, reasons FROM observation ORDER BY obs_id")
    keys = ["obs_id", "source_id", "resource_id", "property", "value", "unit", "observed_at_us", "observed_at_raw", "received_at_us", "quality", "reasons"]
    return [dict(zip(keys, r)) for r in cur]


def _only(kernel, prop):
    return [r for r in _rows(kernel) if r["property"] == prop]


# ------------------------------------------------------------------ the raw bytes and identity are preserved exactly

def test_raw_payload_and_claimed_source_are_stored_exactly_and_before_interpretation(world):
    payload = thermostat_payload(T0, fan_on=True, note="  spaced  ")
    receipt = world.s1(note="  spaced  ", fan_on=True)
    (raw,) = [e for e in world.kernel.events("raw") if e["seq"] == receipt.raw_seq]
    assert raw["body"] == payload and raw["source_id"] == world.ids.s1
    assert raw["at"] == world.clock.now


def test_every_payload_is_kept_whatever_its_fate(world):
    sent = [thermostat_payload(T0), b"\xff\xfe not text", b"", b'{"temp_c": NaN, "fw": "1"}']
    for p in sent:
        world.kernel.ingest(world.ids.s1, p)
    assert [e["body"] for e in world.kernel.events("raw")] == sent
    assert world.kernel.verify_chain() is None


def test_explain_walks_from_observation_to_every_decision_that_produced_it(world):
    receipt = world.s1()
    chain = world.kernel.explain(receipt.observation_ids[0])
    assert chain.observation["quality"] == "valid" and chain.observation["source_id"] == world.ids.s1
    assert chain.interpretation["disposition"] == "interpreted" and chain.interpretation["raw_seq"] == receipt.raw_seq
    assert chain.raw["seq"] == receipt.raw_seq and chain.raw["source_id"] == world.ids.s1 and chain.raw["received_at"] == world.clock.now
    assert chain.source_registration["body"]["actor"] == "operator"
    assert chain.mapping["seq"] == world.mapping_ids["s1"] == chain.observation["mapping_id"]
    assert [a["kind"] for a in chain.approvals] == ["mapping_approved"]
    assert chain.approvals[0]["body"]["rationale"] == "reference readings reproduced"


def test_claimed_time_is_kept_next_to_the_normalised_time(world):
    world.s1()
    world.kernel.ingest(world.ids.s1, thermostat_payload(T0).replace(b"2026-10-01T18:00:00Z", b"2026-10-01T20:00:00+02:00"))
    first, second = _only(world.kernel, world.ids.temperature)
    assert first["observed_at_raw"] == "2026-10-01T18:00:00Z" and second["observed_at_raw"] == "2026-10-01T20:00:00+02:00"
    assert first["observed_at_us"] == second["observed_at_us"]                      # same instant, different spelling
    assert second["received_at_us"] == first["received_at_us"]


# ------------------------------------------------------------------ timestamps are never invented, and skew is bounded

def test_a_missing_timestamp_is_invalid_and_is_never_replaced_by_now(world):
    receipt = world.s2("75.2", stamp=False)
    (row,) = _rows(world.kernel)
    assert row["quality"] == "invalid" and row["observed_at_us"] is None and json.loads(row["reasons"]) == ["missing_timestamp"]
    assert receipt.disposition is Disposition.INTERPRETED
    assert world.temp().status is Status.INVALID


@pytest.mark.parametrize("ts, expected_reason", [
    ("2026-10-01T18:00:00", "timestamp_naive"),                                         # no zone: refuse to guess one
    ("yesterday at noon", "missing_timestamp"),                                         # unusable: kept as raw text, never parsed by guessing
    (iso(T0 + timedelta(hours=1)), "timestamp_ahead_of_receipt"),                       # a clock that is an hour fast
])
def test_unusable_or_untrustworthy_timestamps_make_the_observation_invalid(world, ts, expected_reason):
    world.kernel.ingest(world.ids.s1, thermostat_payload(T0).replace(b"2026-10-01T18:00:00Z", ts.encode()))
    rows = _only(world.kernel, world.ids.temperature)
    assert rows[0]["quality"] == "invalid" and json.loads(rows[0]["reasons"]) == [expected_reason]
    assert rows[0]["observed_at_raw"] == ts                                              # the claim is preserved verbatim


def test_clock_skew_within_the_bound_is_accepted_and_beyond_it_is_not(world):
    world.s1(at=T0 + timedelta(seconds=300))
    world.s1(at=T0 + timedelta(seconds=301))
    ok, too_far = _only(world.kernel, world.ids.temperature)
    assert ok["quality"] == "valid" and too_far["quality"] == "invalid"


# ------------------------------------------------------------------ values and units are never silently reinterpreted

@pytest.mark.parametrize("unit, accepted", [("F", True), ("C", True), ("K", False), ("°C", False), ("c", False), ("degF", False), ("", False)])
def test_units_must_match_exactly(world, unit, accepted):
    world.s2("20", unit)
    (row,) = _rows(world.kernel)
    assert (row["quality"] == "valid") is accepted
    if not accepted:
        assert json.loads(row["reasons"]) == ["unit_not_accepted"]


def test_declared_conversion_is_exact_and_the_canonical_unit_is_what_gets_stored(world):
    world.s2("68.9", "F")
    (row,) = _rows(world.kernel)
    assert json.loads(row["value"]) == {"t": "n", "v": "41/2"}                           # exactly 20.5 C; float arithmetic gives 20.500000000000004
    assert row["unit"] == world.ids.canonical_unit


@pytest.mark.parametrize("value, reason", [
    ("NaN", "value_type_mismatch"), ("inf", "value_type_mismatch"), ("warm", "value_type_mismatch"), ("", "value_type_mismatch"),
    ("9999", "value_out_of_range"), ("-41", "value_out_of_range"), ("185.1", "value_out_of_range"),            # 185.1 F is just over 85 C
])
def test_bad_values_are_stored_as_invalid_with_a_reason(world, value, reason):
    world.s2(value, "F" if value != "-41" else "C")
    (row,) = _rows(world.kernel)
    assert row["quality"] == "invalid" and json.loads(row["reasons"]) == [reason]


def test_range_bounds_are_inclusive(world):
    world.s1(temp_c=85)
    world.s1(temp_c=-40, at=T0 + timedelta(seconds=1))
    world.s1(temp_c=Fraction(8500001, 100000), at=T0 + timedelta(seconds=2))
    qualities = [r["quality"] for r in _only(world.kernel, world.ids.temperature)]
    assert qualities == ["valid", "valid", "invalid"]


@pytest.mark.parametrize("kwargs, prop, reason", [
    (dict(fan_on="true"), "fan_on", "value_type_mismatch"),                 # a string is not a boolean
    (dict(fan_on=1), "fan_on", "value_type_mismatch"),                      # 1 is not True
    (dict(temp_c=True), "temperature", "value_type_mismatch"),              # True is not 1 degree
    (dict(temp_c="24.5"), "temperature", "value_type_mismatch"),            # numbers must arrive as numbers
    (dict(temp_c=None), "temperature", "value_type_mismatch"),
])
def test_types_are_never_coerced(world, kwargs, prop, reason):
    world.s1(**kwargs)
    row = next(r for r in _rows(world.kernel) if r["property"] == getattr(world.ids, prop))
    assert row["quality"] == "invalid" and json.loads(row["reasons"]) == [reason]


def test_one_bad_claim_does_not_poison_its_siblings(world):
    world.s1(temp_c=9999)
    by_prop = {r["property"]: r["quality"] for r in _rows(world.kernel)}
    assert by_prop == {world.ids.temperature: "invalid", world.ids.setpoint: "valid", world.ids.fan_on: "valid"}


def test_a_claim_outside_the_mappings_allow_list_is_invalid(world):
    """A two-zone sensor whose mapping authorises only the upstairs zone: the adapter emits an attic claim, the kernel refuses it."""
    kernel, ids = world.kernel, world.ids
    kernel.install_adapter("zs@two-zones", ZoneSensorAdapter(zones={"upstairs": ids.zone, "attic": "hvac.zone.attic"}, property=ids.temperature))
    kernel.register_source("zs-two", "two-zone sensor", actor="operator")
    mapping_id = kernel.propose_mapping(SourceMapping("zs-two", "1", "zs@two-zones", zone_sensor_mapping(ids).targets), actor="operator")
    kernel.approve_mapping(mapping_id, actor="operator", rationale="upstairs readings reproduced", cases=zone_sensor_cases(ids))
    kernel.ingest("zs-two", zone_line(world.clock.now, "70", "F", zone="attic"))
    (row,) = _rows(kernel)
    assert row["resource_id"] == "hvac.zone.attic" and row["quality"] == "invalid" and json.loads(row["reasons"]) == ["target_not_authorized"]
    assert kernel.project("hvac.zone.attic", "temperature", now=world.clock.now).status is Status.UNKNOWN


def test_reconfiguring_an_approved_adapter_is_a_change_of_code_identity(world):
    """Same module, different configuration (the zone routed to another resource): the approval does not carry over, because the
    coverage it rested on exercised the old routing.  The re-routed instance is never run."""
    kernel, ids = world.kernel, world.ids
    kernel._adapters[ids.adapter2].zones["upstairs"] = "hvac.zone.elsewhere"
    receipt = world.s2("75.2", "F")
    assert receipt.disposition is Disposition.QUARANTINED and receipt.reasons == (Reason.ADAPTER_CODE_CHANGED,)


# ------------------------------------------------------------------ repeats, ordering and clocks

def test_an_exact_retransmission_keeps_both_raw_rows_and_both_typed_rows(world):
    first = world.s1()
    second = world.s1()
    assert first.raw_seq != second.raw_seq and len(world.kernel.events("raw")) == 2
    assert len(_only(world.kernel, world.ids.temperature)) == 2
    projection = world.temp()
    assert projection.status is Status.KNOWN and projection.agreeing_sources == 1            # not counted twice
    assert [reason for _, reason in projection.excluded if reason is Reason.DUPLICATE] == [Reason.DUPLICATE]


def test_a_clock_that_steps_backwards_cannot_reorder_what_was_known(world):
    first = world.s1()
    seq_after_first = world.kernel.last_seq
    world.clock.set(T0 - timedelta(seconds=60))                                               # NTP correction, DST bug, whatever
    second = world.s2("75.2")                                                                 # received "before" the first payload by wall time
    assert world.kernel.verify_chain() is None
    raw_times = {e["seq"]: e["at"] for e in world.kernel.events("raw")}
    assert raw_times[second.raw_seq] < raw_times[first.raw_seq]                               # wall time really did go backwards
    then = world.temp(now=T0, upto_seq=seq_after_first)
    assert then.supporting == (first.observation_ids[0],) and then.agreeing_sources == 1      # knowledge horizon is seq, not wall time
    now_known = world.temp(now=T0, upto_seq=world.kernel.last_seq)
    assert now_known.status is Status.KNOWN and now_known.agreeing_sources == 2


def test_ingest_argument_validation(world):
    with pytest.raises(TypeError):
        world.kernel.ingest(world.ids.s1, "a str is not bytes")
    with pytest.raises(ValueError):
        world.kernel.ingest("", b"x")


# ------------------------------------------------------------------ evidence first: a crash cannot lose a payload

def test_a_crash_between_raw_commit_and_derivation_leaves_the_raw_visible_and_repairable(world, monkeypatch):
    kernel = world.kernel
    payload = thermostat_payload(T0)
    real = kernel._derive_entry

    def crash(*a, **kw):
        raise RuntimeError("power cut during derivation")
    monkeypatch.setattr(kernel, "_derive_entry", crash)
    with pytest.raises(RuntimeError):
        kernel.ingest(world.ids.s1, payload)
    monkeypatch.setattr(kernel, "_derive_entry", real)

    (raw,) = kernel.events("raw")
    assert raw["body"] == payload                                                           # the evidence survived
    assert kernel.project(world.ids.zone, world.ids.temperature, now=T0).status is Status.UNKNOWN
    (entry,) = kernel.quarantine_inspect()
    assert entry.raw_seq == raw["seq"] and entry.reasons == (Reason.UNINTERPRETED,) and entry.payload == payload

    kernel.reinterpret([raw["seq"]], actor="operator")                                      # repair is explicit and recorded
    assert kernel.quarantine_inspect() == []
    assert kernel.project(world.ids.zone, world.ids.temperature, now=T0).status is Status.KNOWN
    assert kernel.events("reinterpret")[0]["body"]["raw_seqs"] == [raw["seq"]]


def test_persistence_across_restart(db_path, clock, ids):
    first = build_world(db_path, clock, ids)
    first.s1()
    seq, adapters = first.kernel.last_seq, first.kernel._adapters
    first.kernel.close()
    reopened = EvidenceKernel(db_path, clock, adapters)
    assert reopened.last_seq == seq and reopened.verify_chain() is None
    assert reopened.project(ids.zone, ids.temperature, now=T0).status is Status.KNOWN
    assert reopened.mapping_status(first.mapping_ids["s1"]) == "approved"                     # trust state survives a restart
