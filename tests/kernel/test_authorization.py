"""Decisions 2-4 of the round-3 review: when evidence that could not be interpreted or verified may stand in the way of an action.

``actionable`` is the permission a consequential action needs.  These tests pin how it treats evidence the kernel cannot read
or vouch for:

* Decision 3 - a payload from a source mapped to a target that the kernel could not interpret (quarantined, or a derivation
  that never committed) blocks action on that target, because it could carry newer evidence that changes the answer
  (QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE).  Its relevance cannot be read from its content, so it is judged from what is
  verified: it stops blocking only once the same source has newer verified evidence for the target, or once its receipt time
  proves anything it could say has expired.  Unrelated targets are never affected.
* Decision 2 - a forged record claiming an adapter was absent turns a genuine reading into such a payload.  It is not detected
  (the ledger is not authenticated), but it can never make an action permissible.
* Decision 4 - a missing adapter version leaves the history derived with it unverified, and blocks only where that history
  could still affect the answer.  The version's identity is in the ledger, and restoring it verifies that history.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from fractions import Fraction

import pytest

from guppi.kernel.contract import canon_json
from guppi.kernel import EvidenceKernel, Reason, Status
from guppi.kernel.interpret import adapter_identity
from guppi.sources.zone_sensor import ZoneSensorAdapter
from guppi.kernel import SourceMapping
from guppi.sources.thermostat import ThermostatAdapter
from synthetic import T0, world_adapters, thermostat_cases, thermostat_mapping, thermostat_payload, zone_line, zone_sensor_cases, zone_sensor_mapping
from test_startup_integrity import _append

UNREADABLE = Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE


def json_events(db_path, kind):
    conn = sqlite3.connect(db_path)
    try:
        return [{"seq": seq} for (seq,) in conn.execute("SELECT seq FROM ledger WHERE kind = ?", (kind,))]
    finally:
        conn.close()


def crash_derivation(world, monkeypatch, **payload):
    """A payload whose raw commits but whose derivation never does (e.g. a power cut between the two)."""
    real = world.kernel._derive_entry
    monkeypatch.setattr(world.kernel, "_derive_entry", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("power cut")))
    with pytest.raises(RuntimeError):
        world.kernel.ingest(world.ids.s1, thermostat_payload(world.clock.now, **payload))
    monkeypatch.setattr(world.kernel, "_derive_entry", real)
    return world.kernel.last_seq


def at(world, prop, seconds=None):
    now = world.clock.now if seconds is None else T0 + __import__("datetime").timedelta(seconds=seconds)
    return world.kernel.project(world.ids.zone, prop, now=now)


# ------------------------------------------------------------------ decision 3: uninterpreted evidence that could matter blocks action

def test_an_uninterpreted_payload_from_a_mapped_source_blocks_action_until_it_is_interpreted(world, monkeypatch):
    world.s1()
    assert at(world, world.ids.setpoint).actionable
    world.clock.advance(seconds=10)
    raw_seq = crash_derivation(world, monkeypatch, setpoint_c=30)
    p = at(world, world.ids.setpoint)
    assert (p.status, p.estimate, p.quarantined_raw_seqs, p.actionable) == (Status.KNOWN, 22, (raw_seq,), False)
    assert UNREADABLE in p.uncertainties                                    # the newer payload may say something else entirely
    world.kernel.reinterpret([raw_seq], actor="operator")
    p = at(world, world.ids.setpoint)
    assert (p.estimate, p.actionable, p.uncertainties) == (30, True, ())


def test_it_never_blocks_a_target_its_source_was_never_mapped_to(world, monkeypatch):
    from test_value_validation import ModeAdapter, case
    from guppi.kernel import PropertySpec, ResourceSpec, SourceMapping, TargetSpec
    k = world.kernel
    k.install_adapter("mode@1", ModeAdapter())
    k.register_resource(ResourceSpec("dev.hvac", "hvac", "HVAC", {"mode": PropertySpec("enum", enum_values=("off", "cool"), max_ttl_seconds=600)}), actor="op")
    k.register_source("m1", "mode source", actor="op")
    mapping_id = k.propose_mapping(SourceMapping("m1", "1", "mode@1", {("dev.hvac", "mode"): TargetSpec({})}), actor="op")
    k.approve_mapping(mapping_id, actor="op", rationale="x", cases=[case("off", "off"), case("cool", "cool")])
    k.ingest("m1", f"mode=cool;t={int(T0.timestamp())}".encode())
    crash_derivation(world, monkeypatch)
    assert not at(world, world.ids.setpoint).actionable
    assert k.project("dev.hvac", "mode", now=world.clock.now).actionable   # the thermostat has nothing to say about this


def test_it_stops_blocking_once_the_same_source_has_newer_verified_evidence_beyond_the_skew_allowance(world, monkeypatch):
    """A report 10 s later is not established newer: the lost payload's claims could be timed up to 300 s after its receipt.
    One received more than 300 s later is."""
    world.s1()
    world.clock.advance(seconds=10)
    lost = crash_derivation(world, monkeypatch)
    world.clock.advance(seconds=10)
    world.s1(setpoint_c=23)
    p = at(world, world.ids.setpoint)
    assert (p.estimate, p.actionable, p.quarantined_raw_seqs) == (23, False, (lost,))
    world.clock.advance(seconds=291)
    world.s1(setpoint_c=24)
    p = at(world, world.ids.setpoint)
    assert (p.estimate, p.actionable, p.quarantined_raw_seqs) == (24, True, ())


# ------------------------------------------------------------------ regressions found by the independent review of round 4

def test_a_delayed_older_sample_does_not_hide_a_lost_newer_payload(world, monkeypatch):
    """Receipt order is not event order: setpoint 30 (timed T0+10) is lost; a buffered sample timed T0+5 arrives after it."""
    world.clock.advance(seconds=10)
    lost = crash_derivation(world, monkeypatch, setpoint_c=30)
    world.clock.advance(seconds=10)
    world.kernel.ingest(world.ids.s1, thermostat_payload(T0 + __import__("datetime").timedelta(seconds=5), setpoint_c=22))
    p = at(world, world.ids.setpoint)
    assert (p.estimate, p.actionable, p.quarantined_raw_seqs) == (22, False, (lost,))


def test_a_forged_adapter_absence_record_cannot_promote_a_delayed_older_sample(world, db_path):
    from datetime import timedelta
    world.clock.advance(seconds=10)
    newest = world.s1(setpoint_c=30)
    world.clock.advance(seconds=10)
    world.kernel.ingest(world.ids.s1, thermostat_payload(T0 + timedelta(seconds=5), setpoint_c=22))
    adapters, clock = dict(world.kernel._adapters), world.clock
    world.kernel.close()
    forge_adapter_absence(db_path, newest.raw_seq)
    p = EvidenceKernel(db_path, clock, adapters).project(world.ids.zone, world.ids.setpoint, now=clock.now)
    assert (p.estimate, p.actionable) == (22, False) and UNREADABLE in p.uncertainties


def bound_firmware_1(world, until_s=300):
    """Retire firmware 1 the way an operator must for firmware-2 payloads to be read once its adapter is gone (gate 3): its
    meaning is re-approved for receipts before T0+until_s, and its readings are reinterpreted under it.  Its history stays
    approved; only its adapter will be missing."""
    from datetime import timedelta
    k, ids = world.kernel, world.ids
    raws = [e["seq"] for e in k.events("raw") if e["source_id"] == ids.s1]
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="firmware 1 is being retired")
    bounded = k.propose_mapping(replace(thermostat_mapping(ids), revision=2, valid_until=T0 + timedelta(seconds=until_s)), actor="operator")
    k.approve_mapping(bounded, actor="operator", rationale="firmware 1, until the upgrade", cases=thermostat_cases(ids))
    k.reinterpret(raws, actor="operator", mapping_id=bounded)
    return bounded


def test_evidence_the_projection_excludes_supersedes_nothing(world, db_path):
    """The firmware-1 adapter is retired, so the firmware-1 reading (22) is unverified.  A firmware-2 reading (23) arrives later,
    and then the firmware-2 mapping is revoked: the revoked reading cannot vouch that the unverified one is out of date."""
    k, ids = world.kernel, world.ids
    world.s1()
    bound_firmware_1(world)
    adapters = {ids.adapter2: k._adapters[ids.adapter2]}
    k.close()
    k = EvidenceKernel(db_path, world.clock, adapters)
    k.install_adapter("tstat@2", ThermostatV2(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    v2 = k.propose_mapping(SourceMapping(ids.s1, "2", "tstat@2", thermostat_mapping(ids).targets), actor="operator")
    k.approve_mapping(v2, actor="operator", rationale="firmware 2", cases=[replace(c, payload=thermostat_payload(T0, fw="2", fan_on=b'"fan_on": true' in c.payload))
                                                                          for c in thermostat_cases(ids)])
    world.clock.advance(seconds=400)
    assert k.ingest(ids.s1, thermostat_payload(world.clock.now, fw="2", setpoint_c=23)).reasons == ()       # read, verified
    k.revoke_mapping(v2, actor="operator", rationale="firmware 2 meaning withdrawn")
    p = k.project(ids.zone, ids.setpoint, now=world.clock.now)
    assert (p.estimate, p.actionable) == (22, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties


def test_an_unverified_record_blocks_even_if_it_says_nothing_about_the_target(world, db_path):
    """A forged 'interpreted' record that simply omits the thermostat's setpoint, while the thermostat adapter is not installed:
    the record cannot be re-derived, so what it omits cannot be trusted any more than what it says."""
    from synthetic import add_thermostat_clone, send
    k, ids = world.kernel, world.ids
    add_thermostat_clone(world, "tstat-b")
    genuine = world.s1(setpoint_c=30)
    send(world, "tstat-b", setpoint_c=22)
    adapters, clock = {ref: a for ref, a in k._adapters.items() if ref != ids.adapter1}, world.clock
    k.close()

    conn = sqlite3.connect(db_path)
    body = json.loads(conn.execute("SELECT body FROM ledger WHERE seq = ?", (genuine.raw_seq + 1,)).fetchone()[0])
    conn.close()
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [genuine.raw_seq]})
    entry = body["entries"][0]
    entry["interpretation"][0] = event
    entry["observations"] = [o[:1] + [event] + o[2:] for o in entry["observations"] if o[5] != ids.setpoint]   # the setpoint is left out
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": body["skew_us"], "entries": [entry]})
    p = EvidenceKernel(db_path, clock, adapters).project(ids.zone, ids.setpoint, now=clock.now)
    assert (p.estimate, p.actionable) == (22, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties


def test_a_payload_read_only_under_a_revoked_revision_blocks_until_the_current_one_reads_it(world):
    k, ids = world.kernel, world.ids
    world.s1()
    raw = world.s2("86", "F").raw_seq                                           # 30 C under revision 1
    k.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="re-validating")
    revised = k.propose_mapping(replace(zone_sensor_mapping(ids), revision=2), actor="operator")
    k.approve_mapping(revised, actor="operator", rationale="re-validated", cases=zone_sensor_cases(ids))
    p = at(world, ids.temperature)
    assert (p.estimate, p.actionable, p.quarantined_raw_seqs) == (Fraction(49, 2), False, (raw,))
    k.reinterpret([raw], actor="operator", mapping_id=revised)
    assert at(world, ids.temperature).status is Status.DISPUTED                 # what revision 2 says about it does matter


def test_a_source_withdrawn_without_replacement_blocks_nothing(world):
    world.s1()
    world.kernel.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="sensor decommissioned")
    for _ in range(3):
        world.clock.advance(minutes=30)
        world.s2("86", "F")                                                     # still on the network: quarantined, no meaning
        world.s1()
    p = at(world, world.ids.temperature)
    assert (p.actionable, p.quarantined_raw_seqs) == (True, ())


def test_unverified_history_of_a_source_never_mapped_to_the_target_blocks_nothing(world, db_path):
    from synthetic import send
    k, ids = world.kernel, world.ids
    k.install_adapter("clone:s3", ThermostatAdapter(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    k.register_source("s3", "thermostat approved for temperature and fan only", actor="operator")
    targets = {t: spec for t, spec in thermostat_mapping(ids).targets.items() if t[1] != ids.setpoint}
    mapping_id = k.propose_mapping(SourceMapping("s3", "1", "clone:s3", targets), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[replace(c, expect=tuple(e for e in c.expect if e.property != ids.setpoint))
                                                                         for c in thermostat_cases(ids)])
    send(world, "s3", setpoint_c=25)                                            # its setpoint claim is stored unauthorised
    world.s1()
    adapters = {ref: a for ref, a in k._adapters.items() if ref != "clone:s3"}
    k.close()
    reopened = EvidenceKernel(db_path, world.clock, adapters)
    assert reopened.unverified_derivations()
    p = reopened.project(ids.zone, ids.setpoint, now=world.clock.now)
    assert (p.estimate, p.actionable, p.uncertainties) == (22, True, ())


def test_an_unverified_record_cannot_authorise_its_own_claim_for_a_target_its_source_was_never_mapped_to(world, db_path):
    """Whether a restored row is authorised is recorded content too.  A forged reinterpretation of the never-mapped source's
    payload drops TARGET_NOT_AUTHORIZED from its setpoint claim, so rule 1 keeps that claim live.  The source reads nothing for
    the target, so nothing blocks it as unreadable evidence - but the answer would differ without the unverified row, so it
    rests on it, and is not actionable."""
    from synthetic import send
    k, ids = world.kernel, world.ids
    k.install_adapter("clone:s3", ThermostatAdapter(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    k.register_source("s3", "thermostat approved for temperature and fan only", actor="operator")
    targets = {t: spec for t, spec in thermostat_mapping(ids).targets.items() if t[1] != ids.setpoint}
    mapping_id = k.propose_mapping(SourceMapping("s3", "1", "clone:s3", targets), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[replace(c, expect=tuple(e for e in c.expect if e.property != ids.setpoint))
                                                                         for c in thermostat_cases(ids)])
    raw = send(world, "s3", setpoint_c=30).raw_seq                              # the only setpoint evidence there is
    adapters = {ref: a for ref, a in k._adapters.items() if ref != "clone:s3"}
    k.close()
    record = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (raw + 1,)).fetchone()[0])
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw]})
    entry = record["entries"][0]
    forged = []
    for o in map(list, entry["observations"]):
        o[1] = event
        if o[5] == ids.setpoint:
            assert (o[16], json.loads(o[17])) == ("invalid", ["target_not_authorized"])
            o[16], o[17] = "valid", "[]"
        forged.append(o)
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": record["skew_us"], "entries": [
        {"raw_seq": raw, "fingerprints": entry["fingerprints"], "observations": forged, "interpretation": [event, *entry["interpretation"][1:]]}]})
    reopened = EvidenceKernel(db_path, world.clock, adapters)
    p = reopened.project(ids.zone, ids.setpoint, now=world.clock.now)
    assert (p.status, p.estimate, p.actionable, p.uncertainties) == (Status.KNOWN, 30, False, (Reason.DERIVATION_UNVERIFIED,))


def test_it_stops_blocking_once_its_receipt_time_proves_anything_it_could_say_has_expired(world, monkeypatch):
    """The temperature's longest TTL is 600 s and a claim cannot be timed more than 300 s after receipt: 900 s after the lost
    payload arrived, nothing in it could still be current, and the zone sensor's fresh reading is actionable again.  The
    setpoint's TTL is 3600 s, so for the setpoint the same payload still blocks."""
    crash_derivation(world, monkeypatch)
    world.clock.advance(seconds=899)
    world.s2("75.2", "F")
    assert UNREADABLE in at(world, world.ids.temperature).uncertainties
    world.clock.advance(seconds=1)
    world.s2("75.2", "F")
    t = at(world, world.ids.temperature)
    assert (t.status, t.estimate, t.actionable, t.quarantined_raw_seqs) == (Status.KNOWN, 24, True, ())   # it can no longer matter
    assert UNREADABLE in at(world, world.ids.setpoint).uncertainties


# ------------------------------------------------------------------ decision 2: a forged "adapter absent" record cannot permit an action

def forge_adapter_absence(db_path, raw_seq):
    """Append a reinterpretation of a genuine payload with a record claiming its adapter was not installed: the gate quarantines it."""
    genuine = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (raw_seq + 1,)).fetchone()[0])
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw_seq]})
    absent = {ref: None for ref in genuine["entries"][0]["fingerprints"]}
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": genuine["skew_us"], "entries": [
        {"raw_seq": raw_seq, "fingerprints": absent, "observations": [],
         "interpretation": [event, raw_seq, None, None, "quarantined", '["adapter_unavailable"]', None, "{}"]}]})


@pytest.mark.parametrize("with_adapters", [True, False], ids=["adapters-installed", "no-adapters"])
def test_a_forged_adapter_absence_record_cannot_make_an_action_permissible(world, db_path, with_adapters):
    """The forgery hides the newer setpoint (30) behind a quarantine, leaving the older 22 as the only interpreted reading.  The
    record reproduces (the ledger is not authenticated, so it is not detected), but the hidden payload is evidence the answer
    may be missing: the answer is shown, and no action may rest on it."""
    world.s1()
    world.clock.advance(seconds=10)
    newer = world.s1(setpoint_c=30)
    adapters, clock = dict(world.kernel._adapters), world.clock
    world.kernel.close()
    forge_adapter_absence(db_path, newer.raw_seq)
    k = EvidenceKernel(db_path, clock, adapters if with_adapters else {})
    p = k.project(world.ids.zone, world.ids.setpoint, now=clock.now)
    assert (p.status, p.estimate, p.quarantined_raw_seqs, p.actionable) == (Status.KNOWN, 22, (newer.raw_seq,), False)
    assert UNREADABLE in p.uncertainties


# ------------------------------------------------------------------ decision 4: adapter versions are retained, restorable, and only block what they could affect

@pytest.fixture
def upgraded(world, db_path):
    """The zone sensor's adapter is reconfigured: the old version is revoked and a new revision approved, then the sensor reports
    again 400 s later (more than the 300 s skew allowance, so that reading is established to be newer).  The kernel is closed."""
    k, ids = world.kernel, world.ids
    world.s1()
    world.s2("75.2", "F")
    old = k._adapters[ids.adapter2]
    new = ZoneSensorAdapter(zones={"upstairs": ids.zone, "loft": ids.zone}, property=ids.temperature)
    k.install_adapter(ids.adapter2, new)
    k.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="adapter reconfigured")
    revised = k.propose_mapping(replace(zone_sensor_mapping(ids), revision=2), actor="operator")
    k.approve_mapping(revised, actor="operator", rationale="re-validated", cases=zone_sensor_cases(ids))
    world.clock.advance(seconds=400)
    world.s2("77", "F")
    adapters = dict(k._adapters)
    k.close()
    return world, adapters, old


def test_the_ledger_records_each_adapter_versions_identity(upgraded, db_path):
    world, adapters, old = upgraded
    k = EvidenceKernel(db_path, world.clock, adapters)
    versions = {(v["adapter_ref"], v["fingerprint"]): v for v in k.adapter_versions()}
    for adapter in (adapters[world.ids.adapter1], adapters[world.ids.adapter2], old):
        identity = adapter_identity(adapter)
        entry = next(v for v in versions.values() if v["identity"] == identity)
        assert entry["fingerprint"] == __import__("hashlib").sha256(canon_json(identity)).hexdigest()   # the identifier is the identity's hash


def test_a_missing_version_leaves_only_its_own_history_unverified_and_blocks_only_where_it_could_matter(upgraded, db_path):
    world, adapters, old = upgraded
    k = EvidenceKernel(db_path, world.clock, adapters)
    missing = [v for v in k.adapter_versions() if v["waiting_derivations"]]
    assert [(v["adapter_ref"], v["installed"], v["archived"]) for v in missing] == [(world.ids.adapter2, False, False)]
    assert k.unverified_derivations()                                         # the old zone-sensor history
    t = k.project(world.ids.zone, world.ids.temperature, now=world.clock.now)
    assert (t.estimate, t.actionable, t.uncertainties) == (25, True, ())      # superseded by the newer, verified reading
    assert k.project(world.ids.zone, world.ids.setpoint, now=world.clock.now).uncertainties == ()   # the thermostat is unrelated
    before_revocation = next(e["seq"] for e in k.events("mapping_revoked")) - 1
    then = k.project(world.ids.zone, world.ids.temperature, now=T0, upto_seq=before_revocation)    # then, that history WAS the answer
    assert Reason.DERIVATION_UNVERIFIED in then.uncertainties and not then.actionable


@pytest.mark.parametrize("how", ["at-open", "installed-later"])
def test_restoring_the_archived_version_verifies_its_history(upgraded, db_path, how):
    world, adapters, old = upgraded
    if how == "at-open":
        k = EvidenceKernel(db_path, world.clock, adapters, archived_adapters=[old])
    else:
        k = EvidenceKernel(db_path, world.clock, adapters)
        assert k.install_archived_adapter(old) == next(v["fingerprint"] for v in k.adapter_versions() if v["identity"] == adapter_identity(old))
    assert k.unverified_derivations() == []
    assert all(v["waiting_derivations"] == 0 for v in k.adapter_versions())
    entry = next(v for v in k.adapter_versions() if v["identity"] == adapter_identity(old))
    assert (entry["installed"], entry["archived"]) == (False, True)
    before_revocation = next(e["seq"] for e in k.events("mapping_revoked")) - 1
    assert k.project(world.ids.zone, world.ids.temperature, now=T0, upto_seq=before_revocation).actionable   # verified history
    assert k.rebuild_into(":memory:").unverified_derivations() == []          # the rebuilt kernel keeps the archive


def test_an_archived_version_is_never_run_on_new_evidence(upgraded, db_path):
    world, adapters, old = upgraded
    k = EvidenceKernel(db_path, world.clock, {world.ids.adapter1: adapters[world.ids.adapter1]}, archived_adapters=[old])
    receipt = k.ingest(world.ids.s2, zone_line(world.clock.now, "77", "F"))
    assert receipt.reasons == (Reason.ADAPTER_UNAVAILABLE,)                    # archived for verification only


def test_without_an_established_newer_reading_the_unverified_history_still_blocks(world, db_path):
    """Same upgrade, but the new reading comes only 100 s later: within the 300 s skew allowance, the old (unverifiable) reading
    could be the newer one, so it still blocks."""
    k, ids = world.kernel, world.ids
    world.s2("75.2", "F")
    k.install_adapter(ids.adapter2, ZoneSensorAdapter(zones={"upstairs": ids.zone, "loft": ids.zone}, property=ids.temperature))
    k.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="adapter reconfigured")
    k.approve_mapping(k.propose_mapping(replace(zone_sensor_mapping(ids), revision=2), actor="operator"), actor="operator", rationale="x",
                      cases=zone_sensor_cases(ids))
    world.clock.advance(seconds=100)
    world.s2("77", "F")
    adapters = dict(k._adapters)
    k.close()
    reopened = EvidenceKernel(db_path, world.clock, adapters)
    t = reopened.project(ids.zone, ids.temperature, now=world.clock.now)
    assert t.estimate == 25 and Reason.DERIVATION_UNVERIFIED in t.uncertainties and not t.actionable


class ThermostatV2(ThermostatAdapter):
    """Firmware 2 of the same thermostat, decoded by its own adapter version."""


def test_a_version_that_still_probes_every_payload_is_needed_to_verify_new_history_too(world, db_path):
    """Two firmware generations of one thermostat, each with its own approved mapping and adapter.  Every payload is probed by
    both adapters (which version does it declare?), so the firmware-2 reading depends on the firmware-1 adapter as well.
    Without that version, both readings stay unverified, and nothing about the setpoint is actionable."""
    k, ids = world.kernel, world.ids
    world.s1()                                                                 # firmware 1, setpoint 22, at T0
    k.install_adapter("tstat@2", ThermostatV2(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    v2 = k.propose_mapping(SourceMapping(ids.s1, "2", "tstat@2", thermostat_mapping(ids).targets), actor="operator")
    k.approve_mapping(v2, actor="operator", rationale="firmware 2 reproduces the reference readings",
                      cases=[replace(c, payload=thermostat_payload(T0, fw="2", fan_on=b'"fan_on": true' in c.payload)) for c in thermostat_cases(ids)])
    world.clock.advance(seconds=400)
    newer = k.ingest(ids.s1, thermostat_payload(world.clock.now, fw="2", setpoint_c=23))
    adapters = {ref: a for ref, a in k._adapters.items() if ref != ids.adapter1}
    k.close()
    reopened = EvidenceKernel(db_path, world.clock, adapters)
    assert (newer.raw_seq, newer.raw_seq) in reopened.unverified_derivations()
    p = reopened.project(ids.zone, ids.setpoint, now=world.clock.now)
    assert (p.estimate, p.actionable) == (23, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties


def _row(at_s, *, until_s=None, verified=True, mapping_status="approved", reasons=(), latest=True):
    from guppi.kernel.contract import Basis, Quality
    from guppi.kernel.project import ObsRow
    at_us = int(T0.timestamp() + at_s) * 1_000_000
    until_us = at_us if until_s is None else int(T0.timestamp() + until_s) * 1_000_000
    return ObsRow(obs_id=1, source_id="s", value=22, quality=Quality.VALID, earliest_us=at_us, latest_us=until_us, received_at_us=until_us,
                  ttl_seconds=3600, basis=Basis.MEASURED, latest_interpretation=latest, mapping_status=mapping_status, verified=verified,
                  reasons=tuple(reasons))


@pytest.mark.parametrize("now_s, newer, old_skew_s, matters", [
    (10, _row(400), 300, True),                  # the newer verified report has not happened yet at now: the unreadable one may be the answer
    (400, _row(400), 300, False),                # it has, and it is established newer than anything the old payload could say (T0 + 300 s)
    (400, _row(250), 300, True),                 # within the skew allowance: the old payload could still be the newer report
    (400, _row(300), 300, True),                 # exactly at the bound: a hidden claim may be timed exactly there too
    (400, _row(250, until_s=400), 300, True),    # a receipt-bounded report that may have happened before the bound proves nothing
    (400, _row(350, until_s=500), 300, True),    # one that may not have happened yet at now proves nothing either
    (400, _row(400), 7200, True),                # derived under a laxer allowance, the old payload could be timed up to 2 h after receipt
    (400, _row(400, verified=False), 300, True),                       # unverified evidence supersedes nothing
    (400, _row(400, mapping_status="revoked"), 300, True),             # nor does evidence the projection excludes
    (400, _row(400, reasons=(Reason.TARGET_NOT_AUTHORIZED,)), 300, True),
    (400, _row(400, latest=False), 300, True),
    (3899, None, 300, True),                     # with no newer report, it matters until even its latest possible time (T0 + 300 s) ...
    (3901, None, 300, False),                    # ... has outlived the property's longest TTL (3600 s)
])
def test_unreadable_evidence_stops_mattering_only_when_verified_bounds_prove_it(now_s, newer, old_skew_s, matters):
    from guppi.kernel.project import could_still_matter, newest_verified
    now_us = int(T0.timestamp() + now_s) * 1_000_000
    newest = newest_verified([newer] if newer else [], now_us).get("s")
    assert could_still_matter(int(T0.timestamp()) * 1_000_000, max(300, old_skew_s) * 1_000_000, newest, now_us, 3600 * 1_000_000) is matters


def test_a_restored_derivation_is_bounded_by_the_skew_allowance_it_was_made_under(db_path, clock, ids):
    """A lax kernel (2 h allowance) admitted a setpoint of 30 timed an hour after its receipt.  A strict kernel (300 s) cannot
    vouch for it, so it stays unverified.  Later the strict kernel receives a verified 22, timed at its own receipt, 600 s after
    the first.  That newer receipt does not prove the old claim superseded: under the allowance it was made under, the old claim
    could be timed up to 2 h after its receipt, and once that time has come it is the newest word - unverified, so not actionable."""
    from datetime import timedelta
    from synthetic import build_world, world_adapters
    world = build_world(db_path, clock, ids)
    world.kernel.close()
    first = clock.now
    lax = EvidenceKernel(db_path, clock, world_adapters(ids), max_future_skew_s=7200)
    lax.ingest(ids.s1, thermostat_payload(first + timedelta(hours=1), setpoint_c=30))
    lax.close()
    strict = EvidenceKernel(db_path, clock, world_adapters(ids))
    clock.advance(seconds=600)
    strict.ingest(ids.s1, thermostat_payload(clock.now, setpoint_c=22))
    p = strict.project(ids.zone, ids.setpoint, now=first + timedelta(hours=1, minutes=1))
    assert (p.estimate, p.actionable) == (30, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties


def test_an_unverified_record_cannot_promote_itself_by_the_time_it_claims(world, db_path):
    """The firmware-1 adapter is retired, so a forged record of the firmware-1 reading cannot be re-derived.  It claims 35, timed
    1000 s after the payload's receipt - impossible for a genuine claim (more than 300 s ahead), and later than the verified
    firmware-2 reading (23, at T0+400) that proves the payload itself out of date.  The answer would be 35 only because of the
    unverified record, so it authorises nothing."""
    from datetime import timedelta
    k, ids = world.kernel, world.ids
    world.s1()                                                                  # firmware 1, 22, at T0
    bound_firmware_1(world)
    k.close()
    record_seq = max(e["seq"] for e in json_events(db_path, "derivation"))     # its reinterpretation under the bounded meaning
    body = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (record_seq,)).fetchone()[0])
    genuine_raw = body["entries"][0]["raw_seq"]
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [genuine_raw]})
    entry = body["entries"][0]
    entry["interpretation"][0] = event
    later = int((T0 + timedelta(seconds=1000)).timestamp()) * 1_000_000
    for o in entry["observations"]:
        o[1] = event
        if o[5] == ids.setpoint:
            o[6] = o[8] = '{"t":"n","v":"35"}'
            o[10] = o[12] = o[13] = later
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": body["skew_us"], "entries": [entry]})
    k = EvidenceKernel(db_path, world.clock, {ids.adapter2: world_adapters(ids)[ids.adapter2]})
    k.install_adapter("tstat@2", ThermostatV2(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    v2 = k.propose_mapping(SourceMapping(ids.s1, "2", "tstat@2", thermostat_mapping(ids).targets), actor="operator")
    k.approve_mapping(v2, actor="operator", rationale="firmware 2", cases=[replace(c, payload=thermostat_payload(T0, fw="2", fan_on=b'"fan_on": true' in c.payload))
                                                                          for c in thermostat_cases(ids)])
    world.clock.set(T0 + timedelta(seconds=400))
    assert k.ingest(ids.s1, thermostat_payload(world.clock.now, fw="2", setpoint_c=23)).reasons == ()       # read, verified
    p = k.project(ids.zone, ids.setpoint, now=T0 + timedelta(seconds=1100))
    assert (p.estimate, p.actionable) == (35, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties



# ------------------------------------------------------------------ retention: a genuine code change, and versions that must never be used

CODE_V1 = """from guppi.sources.zone_sensor import ZoneSensorAdapter


class CodeVersionedAdapter(ZoneSensorAdapter):
    def parse(self, payload):
        return ZoneSensorAdapter.parse(self, payload)          # version 1
"""
CODE_V2 = CODE_V1.replace("# version 1", "# version 2: same behaviour, different code")


def _load(path, name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_an_older_code_version_restored_from_retained_source_verifies_its_history(world, db_path, tmp_path):
    """Version 1 of an adapter's module is replaced by version 2 in the running code base.  Retained as source, version 1 can be
    loaded beside it - not under the module name version 2 now holds - and is identified by its own code, not by that name."""
    import sys
    from guppi.kernel import SourceMapping as SM
    k, ids, name = world.kernel, world.ids, "guppi_test_code_versioned_adapter"
    (tmp_path / "v1.py").write_text(CODE_V1)
    (tmp_path / "v2.py").write_text(CODE_V2)
    try:
        sys.modules[name] = v1 = _load(tmp_path / "v1.py", name)
        k.install_adapter("cv", v1.CodeVersionedAdapter(zones={"upstairs": ids.zone}, property=ids.temperature))
        k.register_source("s4", "a zone sensor whose adapter code is upgraded", actor="operator")
        first = k.propose_mapping(SM("s4", "1", "cv", zone_sensor_mapping(ids).targets), actor="operator")
        k.approve_mapping(first, actor="operator", rationale="v1", cases=zone_sensor_cases(ids))
        k.ingest("s4", zone_line(world.clock.now, "75.2", "F"))
        sys.modules[name] = v2 = _load(tmp_path / "v2.py", name)                   # the upgrade
        k.install_adapter("cv", v2.CodeVersionedAdapter(zones={"upstairs": ids.zone}, property=ids.temperature))
        k.revoke_mapping(first, actor="operator", rationale="code upgraded")
        second = k.propose_mapping(SM("s4", "1", "cv", zone_sensor_mapping(ids).targets, revision=2), actor="operator")
        k.approve_mapping(second, actor="operator", rationale="v2", cases=zone_sensor_cases(ids))
        world.clock.advance(seconds=400)
        k.ingest("s4", zone_line(world.clock.now, "77", "F"))
        current = {**world_adapters(ids), "cv": k._adapters["cv"]}
        k.close()
        retained = _load(tmp_path / "v1.py", name).CodeVersionedAdapter(zones={"upstairs": ids.zone}, property=ids.temperature)
        assert sys.modules[name] is v2                                                # version 1 is NOT what the name resolves to
        without = EvidenceKernel(db_path, world.clock, current)
        assert without.unverified_derivations()
        restored = EvidenceKernel(db_path, world.clock, current, archived_adapters=[retained])
        assert restored.unverified_derivations() == []
    finally:
        sys.modules.pop(name, None)


def test_an_archived_version_pinned_by_a_still_approved_mapping_is_never_run_on_new_evidence(world, db_path):
    k, ids = world.kernel, world.ids
    raw = world.s2("75.2", "F").raw_seq
    old = k._adapters[ids.adapter2]
    k.close()
    reopened = EvidenceKernel(db_path, world.clock, {ids.adapter1: world_adapters(ids)[ids.adapter1]}, archived_adapters=[old])
    assert reopened.unverified_derivations() == []                                # it verifies history ...
    assert reopened.ingest(ids.s2, zone_line(world.clock.now, "77", "F")).reasons == (Reason.ADAPTER_UNAVAILABLE,)   # ... and nothing else
    reopened.reinterpret([raw], actor="operator")
    assert reopened.events("derivation")[-1]["body"]["entries"][0]["interpretation"][5] == '["adapter_unavailable"]'


def test_a_version_changed_after_it_was_archived_is_never_used(world, db_path):
    import copy
    k, ids = world.kernel, world.ids
    reader = EvidenceKernel(db_path, world.clock, {ids.adapter1: world_adapters(ids)[ids.adapter1]},
                            archived_adapters=[archived := copy.deepcopy(k._adapters[ids.adapter2])])
    archived.zones = {"upstairs": "hvac.zone.elsewhere"}                         # reconfigured after it was archived
    world.s2("75.2", "F")                                                         # the writer derives with the genuine version
    p = reader.project(ids.zone, ids.temperature, now=world.clock.now)          # catching up: the changed copy is not used ...
    assert not p.actionable and Reason.DERIVATION_UNVERIFIED in p.uncertainties  # ... so it is not verified, and nothing stops
    entry = next(v for v in reader.adapter_versions() if v["adapter_ref"] == ids.adapter2)
    assert (entry["archived"], entry["waiting_derivations"]) == (False, 1)        # and it is not reported as available


def test_versions_waiting_are_only_those_actually_missing(world, db_path):
    k, ids = world.kernel, world.ids
    world.s1()
    k.install_adapter("tstat@2", ThermostatV2(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    v2 = k.propose_mapping(SourceMapping(ids.s1, "2", "tstat@2", thermostat_mapping(ids).targets), actor="operator")
    k.approve_mapping(v2, actor="operator", rationale="firmware 2", cases=[replace(c, payload=thermostat_payload(T0, fw="2", fan_on=b'"fan_on": true' in c.payload))
                                                                          for c in thermostat_cases(ids)])
    world.clock.advance(seconds=400)
    k.ingest(ids.s1, thermostat_payload(world.clock.now, fw="2", setpoint_c=23))
    adapters = {ref: a for ref, a in k._adapters.items() if ref != ids.adapter1}
    k.close()
    versions = {v["adapter_ref"]: v for v in EvidenceKernel(db_path, world.clock, adapters).adapter_versions()}
    assert versions[ids.adapter1]["waiting_derivations"] == 2 and not versions[ids.adapter1]["installed"]
    assert versions["tstat@2"]["waiting_derivations"] == 0 and versions["tstat@2"]["installed"]


def test_a_recorded_identity_that_does_not_hash_to_its_fingerprint_is_refused_at_open(world, db_path):
    from guppi.kernel.store import DerivedStateMismatch
    from test_startup_integrity import rewrite_and_rechain
    k, ids = world.kernel, world.ids
    proposal = world.mapping_ids["s2"]
    k.close()
    body = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (proposal,)).fetchone()[0])
    body["adapter_identity"]["configuration"] = ["dict", []]
    rewrite_and_rechain(db_path, proposal, canon_json(body))
    with pytest.raises(DerivedStateMismatch, match="does not hash to its fingerprint"):
        EvidenceKernel(db_path, world.clock, world_adapters(ids))


class _Unfingerprintable(ZoneSensorAdapter):
    def __init__(self):
        self.opaque = object()


def test_an_unusable_archived_version_leaves_no_file_behind(world, tmp_path):
    from guppi.kernel import GovernanceError
    with pytest.raises(GovernanceError, match="cannot fingerprint"):
        EvidenceKernel(tmp_path / "new.db", world.clock, {}, archived_adapters=[_Unfingerprintable()])
    with pytest.raises(GovernanceError, match="cannot fingerprint"):
        world.kernel.rebuild_into(tmp_path / "rebuilt.db", archived_adapters=[_Unfingerprintable()])
    assert not any((tmp_path / name).exists() for name in ("new.db", "new.db-journal", "rebuilt.db", "rebuilt.db-journal"))


def test_an_unverified_derivation_made_under_a_laxer_allowance_matters_for_that_long(world, db_path):
    """A lax kernel (2 h allowance) derived the firmware-1 reading; its adapter is now retired with its mapping, so the record is
    unverified.  A verified firmware-2 reading 600 s later does not prove it out of date: under the allowance it was derived
    with, the genuine reading could be timed up to 2 h after its receipt.  The record's own (early) time cannot be trusted."""
    from datetime import timedelta
    ids = world.ids
    world.kernel.close()
    lax = EvidenceKernel(db_path, world.clock, world_adapters(ids), max_future_skew_s=7200)
    lax.ingest(ids.s1, thermostat_payload(world.clock.now, setpoint_c=22))
    lax.close()
    k = EvidenceKernel(db_path, world.clock, {ids.adapter2: world_adapters(ids)[ids.adapter2]})
    k.install_adapter("tstat@2", ThermostatV2(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    k.revoke_mapping(world.mapping_ids["s1"], actor="operator", rationale="firmware 1 retired with its adapter")
    v2 = k.propose_mapping(SourceMapping(ids.s1, "2", "tstat@2", thermostat_mapping(ids).targets), actor="operator")
    k.approve_mapping(v2, actor="operator", rationale="firmware 2", cases=[replace(c, payload=thermostat_payload(T0, fw="2", fan_on=b'"fan_on": true' in c.payload))
                                                                          for c in thermostat_cases(ids)])
    world.clock.advance(seconds=600)
    k.ingest(ids.s1, thermostat_payload(world.clock.now, fw="2", setpoint_c=23))
    p = k.project(ids.zone, ids.setpoint, now=world.clock.now + timedelta(seconds=100))
    assert (p.estimate, p.actionable) == (23, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties


# ------------------------------------------------------------------ gaps found by the independent review of round 4

def test_an_unverified_interpretation_superseded_by_a_verified_reinterpretation_blocks_nothing(world, db_path):
    """The old zone-sensor version is missing, so its derivation is unverified, and it blocks while it is the latest word on its
    payload.  Once the payload is explicitly reinterpreted under the current, installed version, the unverified record is
    superseded history and blocks nothing."""
    k, ids = world.kernel, world.ids
    raw = world.s2("75.2", "F").raw_seq
    k.install_adapter(ids.adapter2, ZoneSensorAdapter(zones={"upstairs": ids.zone, "loft": ids.zone}, property=ids.temperature))
    k.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="adapter reconfigured")
    revised = k.propose_mapping(replace(zone_sensor_mapping(ids), revision=2), actor="operator")
    k.approve_mapping(revised, actor="operator", rationale="re-validated", cases=zone_sensor_cases(ids))
    adapters = dict(k._adapters)
    k.close()
    k = EvidenceKernel(db_path, world.clock, adapters)
    assert k.unverified_derivations() and not k.project(ids.zone, ids.temperature, now=world.clock.now).actionable
    k.reinterpret([raw], actor="operator")
    t = k.project(ids.zone, ids.temperature, now=world.clock.now)
    assert (t.estimate, t.actionable, t.uncertainties) == (24, True, ())
    assert k.unverified_derivations()                                           # still unverified, and still listed


def test_a_source_whose_mapping_was_only_proposed_blocks_nothing(world):
    """Its payloads are quarantined (no approved mapping), but no approved meaning ever related it to the target."""
    k, ids = world.kernel, world.ids
    world.s1()
    k.register_source("tstat-new", "a thermostat being commissioned", actor="operator")
    k.propose_mapping(SourceMapping("tstat-new", "1", ids.adapter1, thermostat_mapping(ids).targets), actor="operator")
    assert k.ingest("tstat-new", thermostat_payload(world.clock.now, setpoint_c=30)).reasons == (Reason.NO_APPROVED_MAPPING,)
    p = at(world, ids.setpoint)
    assert (p.estimate, p.actionable, p.uncertainties, p.quarantined_raw_seqs) == (22, True, (), ())


def _load_module(path, name, text):
    import importlib.util
    path.write_text(text)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_identity_names_each_class_and_the_sha256_of_each_defining_modules_source(tmp_path):
    import hashlib
    import inspect
    import sys
    from guppi.kernel.interpret import module_sha256
    import guppi.sources.zone_sensor as zone_sensor
    plain = ZoneSensorAdapter(zones={"upstairs": "r1"})
    text = inspect.getsource(zone_sensor)
    assert adapter_identity(plain) == {"classes": [["guppi.sources.zone_sensor", "ZoneSensorAdapter"]],
                                       "module_source_sha256": {"guppi.sources.zone_sensor": hashlib.sha256(text.encode()).hexdigest()},
                                       "configuration": adapter_identity(plain)["configuration"]}
    try:                                                    # the same classes and configuration, a different base-class module
        sys.modules["guppi_test_base"] = _load_module(tmp_path / "b1.py", "guppi_test_base", CODE_BASE)
        sys.modules["guppi_test_sub"] = _load_module(tmp_path / "s1.py", "guppi_test_sub", CODE_SUB)
        first = sys.modules["guppi_test_sub"].Sub(zones={"upstairs": "r1"})
        never_identified = _load_module(tmp_path / "s0.py", "guppi_test_sub", CODE_SUB + "# another text\n").Sub(zones={"upstairs": "r1"})
        identity = adapter_identity(first)
        sys.modules["guppi_test_base"] = _load_module(tmp_path / "b2.py", "guppi_test_base", CODE_BASE.replace("# v1", "# v2"))
        sys.modules["guppi_test_sub"] = _load_module(tmp_path / "s2.py", "guppi_test_sub", CODE_SUB)
        second = sys.modules["guppi_test_sub"].Sub(zones={"upstairs": "r1"})
        assert identity["classes"] == adapter_identity(second)["classes"] == \
            [["guppi_test_sub", "Sub"], ["guppi_test_base", "Base"], ["guppi.sources.zone_sensor", "ZoneSensorAdapter"]]
        assert identity["module_source_sha256"]["guppi_test_sub"] == adapter_identity(second)["module_source_sha256"]["guppi_test_sub"]
        assert identity["module_source_sha256"]["guppi_test_base"] == hashlib.sha256(CODE_BASE.encode()).hexdigest()
        assert module_sha256(second) != __import__("hashlib").sha256(canon_json(identity)).hexdigest()
        assert adapter_identity(first) == identity                  # identified once, by the text it was loaded from
        with pytest.raises(TypeError, match="cannot identify"):     # its module name holds another Sub: by name it would borrow that text
            adapter_identity(never_identified)
    finally:
        sys.modules.pop("guppi_test_base", None)
        sys.modules.pop("guppi_test_sub", None)


def mapping_pin(k, mapping_id):
    return next(e["body"]["adapter_sha256"] for e in k.events("mapping_proposed") if e["seq"] == mapping_id)


CODE_BASE = """from guppi.sources.zone_sensor import ZoneSensorAdapter


class Base(ZoneSensorAdapter):
    def parse(self, payload):
        return ZoneSensorAdapter.parse(self, payload)          # v1
"""
CODE_SUB = """from guppi_test_base import Base


class Sub(Base):
    pass
"""


# ------------------------------------------------------------------ regressions found by the final review of round 4

from test_value_validation import ModeAdapter, case as mode_case, frame as mode_frame  # noqa: E402
from guppi.kernel import PropertySpec, ResourceSpec, TargetSpec  # noqa: E402
from guppi.kernel.contract import to_us  # noqa: E402


class RetiredModeAdapter(ModeAdapter):
    """The same decoding, a different version (another class): retired at the next open."""


class FirmwareTwoModeAdapter(ModeAdapter):
    def declared_version(self, payload):
        return "2"


def mode_kernel(db_path, clock, adapters):
    k = EvidenceKernel(db_path, clock, adapters)
    k.register_resource(ResourceSpec("dev.hvac", "hvac", "HVAC", {"mode": PropertySpec(
        "enum", enum_values=("off", "cool", "heat", "fan"), consequential_values=("cool", "heat"), max_ttl_seconds=3600)}), actor="op")
    return k


def approve_mode(k, source, ref, *, codes=None, schema="1", **mapping):
    mapping_id = k.propose_mapping(SourceMapping(source, schema, ref, {("dev.hvac", "mode"): TargetSpec({}, codes=codes or {})}, **mapping), actor="op")
    cases = [mode_case(1, "cool"), mode_case(2, "heat")] if codes else [mode_case("cool", "cool"), mode_case("heat", "heat")]
    k.approve_mapping(mapping_id, actor="op", rationale="reproduced", cases=cases)
    return mapping_id


def test_an_unverified_record_cannot_lift_an_uncertainty_that_blocks_action(db_path):
    """m1's newest reports are a receipt-bounded 'cool' and, inside its window, a report with no timestamp: their order is
    uncertain, so nothing is actionable although m2 agrees.  A forged reinterpretation of an old m1 payload (unverified: the
    version it names is retired) places an agreeing, already expired 'cool' after the bad report, which removes the order
    uncertainty - and changes nothing else.  The answer would differ without it, so it rests on it: DERIVATION_UNVERIFIED."""
    from datetime import timedelta
    from synthetic import FakeClock
    clock = FakeClock(T0)
    k = mode_kernel(db_path, clock, {"mode@1": RetiredModeAdapter(), "mode@2": ModeAdapter(), "mode@m2": ModeAdapter()})
    for source in ("m1", "m2"):
        k.register_source(source, "mode source", actor="op")
    cut = T0 + timedelta(seconds=200)
    approve_mode(k, "m1", "mode@1", valid_until=cut)
    approve_mode(k, "m1", "mode@2", revision=2, valid_from=cut, max_delivery_delay_seconds=120)
    approve_mode(k, "m2", "mode@m2")
    old = k.ingest("m1", mode_frame("cool", T0)).raw_seq
    k.close()
    adapters = {"mode@2": ModeAdapter(), "mode@m2": ModeAdapter()}                 # mode@1 retired; its revision has expired
    k = EvidenceKernel(db_path, clock, adapters)
    clock.set(T0 + timedelta(seconds=900))
    k.ingest("m1", b"mode=cool")                                                   # no timestamp: invalid, placed at T0+900
    clock.set(T0 + timedelta(seconds=1000))
    k.ingest("m1", b"mode=cool;ago=60")                                            # some time in [T0+820, T0+940]
    k.ingest("m2", mode_frame("cool", clock.now))
    before = k.project("dev.hvac", "mode", now=clock.now)
    assert not before.actionable and Reason.ORDER_UNCERTAIN in before.uncertainties
    k.close()
    record = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (old + 1,)).fetchone()[0])
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [old]})
    entry = record["entries"][0]
    forged = list(entry["observations"][0])
    at = to_us(T0 + timedelta(seconds=920))
    forged[1], forged[10], forged[11], forged[12], forged[13], forged[19] = event, at, str(at // 1_000_000), at, at, 1   # TTL 1 s
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": record["skew_us"], "entries": [
        {"raw_seq": old, "fingerprints": entry["fingerprints"], "observations": [forged], "interpretation": [event, *entry["interpretation"][1:]]}]})
    k = EvidenceKernel(db_path, clock, adapters)
    assert (event, old) in k.unverified_derivations()
    after = k.project("dev.hvac", "mode", now=clock.now)
    assert (after.supporting, after.actionable) == (before.supporting, False) and Reason.DERIVATION_UNVERIFIED in after.uncertainties


def two_firmware_kernel(db_path, clock):
    """m1 has two approved meanings: firmware 1 (labels, adapter declares "1") and firmware 2 (codes, adapter declares "2").
    A frame that both adapters claim is ambiguous, and the kernel refuses to guess."""
    k = mode_kernel(db_path, clock, {"mode@1": ModeAdapter(), "mode@2": FirmwareTwoModeAdapter()})
    k.register_source("m1", "mode source, two firmware generations", actor="op")
    approve_mode(k, "m1", "mode@1")
    approve_mode(k, "m1", "mode@2", schema="2", codes={"1": "cool", "2": "heat"})
    return k


def test_an_approved_meaning_that_cannot_run_stops_the_others_from_guessing(db_path):
    """With every adapter installed the frame is ambiguous (ADAPTER_ERROR).  Without firmware 1's adapter, firmware 2's alone
    would read it - but firmware 1's could have claimed it too, so the kernel does not guess: the payload is quarantined
    (ADAPTER_UNAVAILABLE), and blocks action, until the adapter is back or its meaning is revoked."""
    from synthetic import FakeClock
    clock = FakeClock(T0)
    k = two_firmware_kernel(db_path, clock)
    assert k.ingest("m1", mode_frame(2, T0)).reasons == (Reason.ADAPTER_ERROR,)
    k.close()
    k = EvidenceKernel(db_path, clock, {"mode@2": FirmwareTwoModeAdapter()})
    assert k.ingest("m1", mode_frame(2, T0)).reasons == (Reason.ADAPTER_UNAVAILABLE,)
    p = k.project("dev.hvac", "mode", now=T0)
    assert (p.status, p.actionable) == (Status.UNKNOWN, False) and Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE in p.uncertainties


def test_a_forged_absence_record_cannot_resolve_an_ambiguity(db_path):
    """A record claiming firmware 1's adapter was absent, and that firmware 2's therefore read the frame, does not reproduce
    under the gates (an approved meaning that cannot run quarantines), so the file is refused at open - like any false record."""
    from synthetic import FakeClock
    from guppi.kernel.store import DerivedStateMismatch
    clock = FakeClock(T0)
    k = two_firmware_kernel(db_path, clock)
    raw = k.ingest("m1", mode_frame(2, T0)).raw_seq
    event = k.last_seq + 1
    v2 = next(m for m in (e["seq"] for e in k.events("mapping_proposed")) if k.events()[m - 1]["body"]["mapping"]["schema_version"] == "2")
    _, received_us, _, sid, payload = __import__("guppi.kernel.store", fromlist=["x"]).read_verified(k._conn, raw, k._seen[raw])
    verdict, entry = k._derive_entry(raw, event, received_us, sid, payload, only_mapping=v2)          # what firmware 2 alone reads
    assert verdict.disposition.value == "interpreted"
    entry["fingerprints"]["mode@1"] = None                                                            # "firmware 1 was not installed"
    skew = k._skew_us
    k.close()
    assert _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw]}) == event
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": skew, "entries": [entry]})
    with pytest.raises(DerivedStateMismatch):
        EvidenceKernel(db_path, clock, {"mode@1": ModeAdapter(), "mode@2": FirmwareTwoModeAdapter()})


def forge_unmapped_setpoint(world, db_path, setpoint_c):
    """s3 is approved for temperature and fan only; its setpoint claim is stored unauthorised.  A forged reinterpretation
    (unverified: s3's adapter is then retired) drops TARGET_NOT_AUTHORIZED from it.  Returns the adapters to reopen with."""
    from synthetic import send
    k, ids = world.kernel, world.ids
    k.install_adapter("clone:s3", ThermostatAdapter(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    k.register_source("s3", "thermostat approved for temperature and fan only", actor="operator")
    targets = {t: spec for t, spec in thermostat_mapping(ids).targets.items() if t[1] != ids.setpoint}
    mapping_id = k.propose_mapping(SourceMapping("s3", "1", "clone:s3", targets), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[replace(c, expect=tuple(e for e in c.expect if e.property != ids.setpoint))
                                                                         for c in thermostat_cases(ids)])
    raw = send(world, "s3", setpoint_c=setpoint_c).raw_seq
    adapters = {ref: a for ref, a in k._adapters.items() if ref != "clone:s3"}
    k.close()
    record = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (raw + 1,)).fetchone()[0])
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw]})
    entry = record["entries"][0]
    forged = [[event if i == 1 else ("valid" if i == 16 and o[5] == ids.setpoint else "[]" if i == 17 and o[5] == ids.setpoint else x)
               for i, x in enumerate(o)] for o in entry["observations"]]
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": record["skew_us"], "entries": [
        {"raw_seq": raw, "fingerprints": entry["fingerprints"], "observations": forged, "interpretation": [event, *entry["interpretation"][1:]]}]})
    return adapters


@pytest.mark.parametrize("genuine", ["uncorroborated", "verified and actionable"])
def test_an_unverified_record_that_joins_an_answer_is_flagged(world, db_path, genuine):
    """A forged agreeing claim joins the answer: it would make an uncorroborated reading look corroborated, or merely be listed
    as evidence for an answer that needs none.  Either way the answer would differ without it, so it rests on it."""
    from synthetic import send
    k, ids = world.kernel, world.ids
    if genuine == "uncorroborated":
        k.install_adapter("clone:tA", ThermostatAdapter(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
        k.register_source("tA", "thermostat whose setpoint meaning is not independently checked", actor="operator")
        targets = dict(thermostat_mapping(ids).targets)
        targets[(ids.zone, ids.setpoint)] = replace(targets[(ids.zone, ids.setpoint)], requires_corroboration=True)
        mapping_id = k.propose_mapping(SourceMapping("tA", "1", "clone:tA", targets), actor="operator")
        k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=thermostat_cases(ids))
        send(world, "tA", setpoint_c=30)
    else:
        world.s1(setpoint_c=30)
    before = k.project(ids.zone, ids.setpoint, now=world.clock.now)
    assert before.actionable is (genuine != "uncorroborated")
    adapters = forge_unmapped_setpoint(world, db_path, 30)
    after = EvidenceKernel(db_path, world.clock, adapters).project(ids.zone, ids.setpoint, now=world.clock.now)
    assert (after.estimate, after.agreeing_sources, after.actionable) == (30, 2, False) and Reason.DERIVATION_UNVERIFIED in after.uncertainties


def test_a_record_made_under_a_stricter_allowance_is_bounded_by_this_kernels(db_path, clock, ids):
    """A strict kernel (0 s) found a firmware-1 reading timed 200 s after its receipt invalid.  Under this kernel's 300 s it
    says setpoint 30 at T0+200 - newer than the verified firmware-2 reading of 23 at T0+100.  The firmware-1 record cannot be
    re-derived (its adapter is retired with its mapping), and its relevance is bounded by the larger allowance, so it blocks."""
    from datetime import timedelta
    from synthetic import build_world
    world = build_world(db_path, clock, ids)
    mapping_s1 = world.mapping_ids["s1"]
    world.kernel.close()
    strict = EvidenceKernel(db_path, clock, world_adapters(ids), max_future_skew_s=0)
    strict.ingest(ids.s1, thermostat_payload(T0 + timedelta(seconds=200), setpoint_c=30))
    strict.close()
    k = EvidenceKernel(db_path, clock, {ids.adapter2: world_adapters(ids)[ids.adapter2]})
    k.install_adapter("tstat@2", ThermostatV2(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    k.revoke_mapping(mapping_s1, actor="operator", rationale="firmware 1 retired with its adapter")
    v2 = k.propose_mapping(SourceMapping(ids.s1, "2", "tstat@2", thermostat_mapping(ids).targets), actor="operator")
    k.approve_mapping(v2, actor="operator", rationale="firmware 2", cases=[replace(c, payload=thermostat_payload(T0, fw="2", fan_on=b'"fan_on": true' in c.payload))
                                                                          for c in thermostat_cases(ids)])
    clock.set(T0 + timedelta(seconds=100))
    k.ingest(ids.s1, thermostat_payload(clock.now, fw="2", setpoint_c=23))
    p = k.project(ids.zone, ids.setpoint, now=T0 + timedelta(seconds=250))
    assert (p.estimate, p.actionable) == (23, False) and Reason.DERIVATION_UNVERIFIED in p.uncertainties


def test_history_is_judged_by_what_was_readable_as_of_its_horizon(world, monkeypatch):
    """As of the horizon at which the newest payload was not yet interpreted, the answer could not rest on it: not actionable.
    Its later reinterpretation does not change that history."""
    lost = crash_derivation(world, monkeypatch, setpoint_c=30)
    world.kernel.reinterpret([lost], actor="operator")
    then = world.kernel.project(world.ids.zone, world.ids.setpoint, now=world.clock.now, upto_seq=lost)
    assert (then.actionable, then.quarantined_raw_seqs) == (False, (lost,))
    assert at(world, world.ids.setpoint).actionable


def test_an_unverified_record_whose_values_do_not_decode_is_refused_at_open(world, db_path):
    """It would fail every projection, unrelated verified ones included: it is malformed, refused like any malformed record."""
    from guppi.kernel.store import DerivedStateMismatch
    k, ids = world.kernel, world.ids
    raw = world.s1(setpoint_c=30).raw_seq
    adapters = {ref: a for ref, a in k._adapters.items() if ref != ids.adapter1}
    k.close()
    record = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (raw + 1,)).fetchone()[0])
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw]})
    entry = record["entries"][0]
    forged = [[event if i == 1 else ('"30"' if i == 6 else x) for i, x in enumerate(o)] for o in entry["observations"]]
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": record["skew_us"], "entries": [
        {"raw_seq": raw, "fingerprints": entry["fingerprints"], "observations": forged, "interpretation": [event, *entry["interpretation"][1:]]}]})
    with pytest.raises(DerivedStateMismatch, match="malformed"):
        EvidenceKernel(db_path, world.clock, adapters)



# ------------------------------------------------------------------ regressions found by the last review of round 4

def test_a_later_record_can_never_narrow_the_window_an_earlier_derivation_opened(db_path, clock, ids):
    """The lax kernel's record (30, timed 1 h after receipt) is unverified and blocks for its 2 h bound.  A forged quarantine of
    the same payload, recorded under 300 s and reproducing without any code, would be verified and bounded by 300 s - so the
    newer verified 22 would 'prove' the payload superseded.  The bound is the largest allowance of any derivation of it."""
    from datetime import timedelta
    from synthetic import build_world
    world = build_world(db_path, clock, ids)
    world.kernel.close()
    first = clock.now
    lax = EvidenceKernel(db_path, clock, world_adapters(ids), max_future_skew_s=7200)
    raw = lax.ingest(ids.s1, thermostat_payload(first + timedelta(hours=1), setpoint_c=30)).raw_seq
    lax.close()
    strict = EvidenceKernel(db_path, clock, world_adapters(ids))
    clock.advance(seconds=600)
    strict.ingest(ids.s1, thermostat_payload(clock.now, setpoint_c=22))
    strict.close()
    genuine = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (raw + 1,)).fetchone()[0])
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw]})
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": 300 * 1_000_000, "entries": [
        {"raw_seq": raw, "fingerprints": {ref: None for ref in genuine["entries"][0]["fingerprints"]}, "observations": [],
         "interpretation": [event, raw, None, None, "quarantined", '["adapter_unavailable"]', None, "{}"]}]})
    strict = EvidenceKernel(db_path, clock, world_adapters(ids))
    p = strict.project(ids.zone, ids.setpoint, now=first + timedelta(hours=1, minutes=1))
    assert (p.estimate, p.actionable) == (22, False) and UNREADABLE in p.uncertainties


@pytest.mark.parametrize("field, forged", [
    ("value", '{"t":"s","v":"30"}'), ("value", '{"t":"x","v":"30"}'), ("value", '{"t":"n","v":"1/0"}'),
    ("value", '{"t":"n","v":"1e30000000"}'), ("ttl", "abc"), ("earliest", "abc"), ("interpretation reasons", '["no_such_reason"]'),
])
def test_a_restored_record_whose_values_a_projection_cannot_use_is_refused_at_open(world, db_path, field, forged):
    """A text where a number belongs, an untyped value, a zero denominator, a costly exponent, a text TTL or time, an unknown
    reason: the kernel never writes these, and a projection could not use them (it would fail, unrelated targets included)."""
    from guppi.kernel.store import DerivedStateMismatch
    k, ids = world.kernel, world.ids
    raw = world.s1(setpoint_c=30).raw_seq
    adapters = {ref: a for ref, a in k._adapters.items() if ref != ids.adapter1}
    k.close()
    record = json.loads(sqlite3.connect(db_path).execute("SELECT body FROM ledger WHERE seq = ?", (raw + 1,)).fetchone()[0])
    event = _append(db_path, "reinterpret", {"actor": "operator", "mapping_id": None, "raw_seqs": [raw]})
    entry = record["entries"][0]
    column = {"value": 6, "ttl": 19, "earliest": 12}.get(field)
    observations = [[event if i == 1 else (forged if i == column and o[5] == ids.setpoint else x) for i, x in enumerate(o)] for o in entry["observations"]]
    interpretation = [event, *entry["interpretation"][1:]]
    if field == "interpretation reasons":
        interpretation[5] = forged
    _append(db_path, "derivation", {"v": 1, "event_seq": event, "skew_us": record["skew_us"], "entries": [
        {"raw_seq": raw, "fingerprints": entry["fingerprints"], "observations": observations, "interpretation": interpretation}]})
    with pytest.raises(DerivedStateMismatch, match="malformed"):
        EvidenceKernel(db_path, world.clock, adapters)


def test_a_gate_3_quarantine_is_re_derived_without_any_adapter(db_path):
    """No adapter code ran on it, so none is needed to verify it: it is verified at open without adapters, and rebuilds."""
    from synthetic import FakeClock
    clock = FakeClock(T0)
    two_firmware_kernel(db_path, clock).close()
    k = EvidenceKernel(db_path, clock, {"mode@2": FirmwareTwoModeAdapter()})
    assert k.ingest("m1", mode_frame(2, T0)).reasons == (Reason.ADAPTER_UNAVAILABLE,)
    k.close()
    bare = EvidenceKernel(db_path, clock, {})
    assert bare.unverified_derivations() == [] and bare.rebuild_into(":memory:") is not None


@pytest.mark.parametrize("order", ["long TTL first", "short TTL first"])
def test_reports_that_differ_in_ttl_are_not_repeats(order):
    """Same source, value and instant, but one mapping keeps it 3600 s and the other 10 s: collapsing them would let arrival
    order decide whether the answer is fresh."""
    from guppi.kernel.project import compute_projection
    from guppi.kernel.contract import PropertySpec
    long, short = replace(_row(0), obs_id=1), replace(_row(0), obs_id=2, ttl_seconds=10)
    rows = [long, short] if order == "long TTL first" else [replace(short, obs_id=1), replace(long, obs_id=2)]
    now = T0 + __import__("datetime").timedelta(seconds=100)
    p = compute_projection("r", "p", PropertySpec("number", "C", lo=0, hi=100, max_ttl_seconds=3600), rows, now=now, upto_seq=10,
                           quarantined_raw_seqs=())
    assert (p.status, p.estimate) == (Status.KNOWN, 22)
