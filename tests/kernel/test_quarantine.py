"""Requirement 5: an unfamiliar source stays quarantined until its meaning is explicitly established.

The unfamiliar device here is a test-local stand-in (``PWR=75`` key=value text, the report's own example).  The real
unfamiliar source for the experiment is introduced in stage 2, after the kernel is frozen.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timedelta, timezone
from fractions import Fraction

import pytest

from guppi.kernel import (
    Claim, ConformanceCase, ConformanceFailure, Disposition, EvidenceKernel, ExpectedObservation, GovernanceError, ParsedPayload, PropertySpec,
    Reason, ResourceSpec, SourceMapping, Status, TargetSpec,
)
from guppi.sources.thermostat import ThermostatAdapter
from synthetic import T0, thermostat_payload

PROBE = b"PWR=75;T=1790877600;fw=1.2"
COMPRESSOR = "dev.compressor"


class ProbeAdapter:
    """What an integrator writes after studying an unfamiliar device's vendor notes."""

    @staticmethod
    def _kv(payload: bytes) -> dict:
        out = {}
        for part in payload.decode("utf-8").split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = v.strip()
        return out

    def declared_version(self, payload: bytes):
        try:
            return self._kv(payload).get("fw")
        except Exception:
            return None

    def parse(self, payload: bytes) -> ParsedPayload:
        kv = self._kv(payload)
        observed = datetime.fromtimestamp(int(kv["T"]), tz=timezone.utc) if "T" in kv else None
        claims = [Claim(COMPRESSOR, "duty", Fraction(kv["PWR"]), "%", observed, kv.get("T"))] if "PWR" in kv else []
        return ParsedPayload(claims, {k: v for k, v in kv.items() if k not in {"PWR", "T", "fw"}})


class _Unprintable:
    def __repr__(self):
        raise RuntimeError("no repr for you")


class HostileAdapter:
    """Passes conformance with b'good', then misbehaves in every way an adapter can."""

    def __init__(self, zone: str = "hvac.zone.upstairs", zone_property: str = "temperature"):
        self.zone, self.zone_property = zone, zone_property      # a target belonging to a *different* source

    def declared_version(self, payload: bytes):
        if payload.startswith(b"probe-raises"):
            raise RuntimeError("probe exploded")
        return "1"

    def parse(self, payload: bytes):
        claim = lambda **kw: Claim(**{"resource_id": COMPRESSOR, "property": "duty", "value": Fraction(50), "unit": "%", "observed_at": T0, **kw})  # noqa: E731
        if payload == b"good":
            return ParsedPayload([claim()])
        if payload.startswith(b"raise"):
            raise RuntimeError("boom")
        if payload == b"not-parsed":
            return {"claims": []}
        if payload == b"bad-types":
            return ParsedPayload([claim(resource_id=123)])
        if payload == b"too-many":
            return ParsedPayload([claim()] * 257)
        if payload == b"nan-unmapped":
            return ParsedPayload([], {"v": float("nan")})
        if payload == b"nan-value":
            return ParsedPayload([claim(value=float("nan"))])
        if payload == b"unprintable-value":
            return ParsedPayload([claim(value=_Unprintable())])
        if payload == b"outside-allow-list":
            return ParsedPayload([claim(property="secret"), claim(resource_id=self.zone, property=self.zone_property, value=99, unit="x")])
        raise AssertionError(f"test bug: unknown hostile payload {payload!r}")


class Impostor(ThermostatAdapter):
    """Same behaviour on paper, different module => different code identity.  Records whether it was ever executed."""
    ran: list = []

    def declared_version(self, payload):
        Impostor.ran.append("declared_version")
        return super().declared_version(payload)

    def parse(self, payload):
        Impostor.ran.append("parse")
        return super().parse(payload)


def strip(projection):
    return dataclasses.replace(projection, upto_seq=0)


@pytest.fixture
def lab(world):
    """The world plus a declared compressor resource and installed (but unapproved) adapters."""
    k = world.kernel
    k.register_resource(ResourceSpec(COMPRESSOR, "compressor", "Compressor", {
        "duty": PropertySpec("number", "%", lo=0, hi=100, tolerance=1, max_ttl_seconds=120)}), actor="operator")
    k.install_adapter("probe@1", ProbeAdapter())
    k.install_adapter("hostile@1", HostileAdapter(world.ids.zone, world.ids.temperature))
    return world


def probe_mapping(version="1.2", source="src.unfamiliar", adapter="probe@1"):
    return SourceMapping(source, version, adapter, {(COMPRESSOR, "duty"): TargetSpec({"%": (1, 0)})})


def probe_case(at=T0):
    return ConformanceCase(PROBE, at, (ExpectedObservation(COMPRESSOR, "duty", 75, at),), provenance="clamp meter on the compressor (synthetic)")


def onboard(lab, source="src.unfamiliar", version="1.2", adapter="probe@1", case=None):
    k = lab.kernel
    k.register_source(source, "unfamiliar device", actor="operator")
    mapping_id = k.propose_mapping(probe_mapping(version, source, adapter), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="PWR confirmed as compressor duty percent against a reference reading", cases=[case or probe_case()])
    return mapping_id


def snapshot(world):
    return [strip(p) for p in world.kernel.project_all(now=world.clock.now)]


def observation_count(kernel):
    return kernel._conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0]


# ------------------------------------------------------------------ gate 1 and 2: identity and meaning are separate, explicit steps

def test_an_unregistered_source_is_quarantined_and_leaves_no_trace_in_state(lab):
    before = snapshot(lab)
    receipt = lab.kernel.ingest("src.unfamiliar", PROBE)
    assert receipt.disposition is Disposition.QUARANTINED and receipt.reasons == (Reason.UNREGISTERED_SOURCE,)
    assert receipt.observation_ids == () and observation_count(lab.kernel) == 0
    assert [e["body"] for e in lab.kernel.events("raw")] == [PROBE]                       # preserved byte-exact
    assert snapshot(lab) == before                                                           # not one projection moved
    (entry,) = lab.kernel.quarantine_inspect()
    assert entry.payload == PROBE and entry.source_id == "src.unfamiliar" and entry.reasons == (Reason.UNREGISTERED_SOURCE,)


def test_pwr_75_is_preserved_and_never_becomes_a_property_or_a_value(lab):
    lab.kernel.ingest("src.unfamiliar", PROBE)
    assert lab.kernel.project(COMPRESSOR, "duty", now=T0).status is Status.UNKNOWN
    assert lab.kernel.project(COMPRESSOR, "PWR", now=T0).status is Status.UNKNOWN
    assert lab.kernel.project(COMPRESSOR, "PWR", now=T0).reasons == (Reason.UNDECLARED_TARGET,)
    assert observation_count(lab.kernel) == 0


def test_registered_but_unmapped_source_is_still_quarantined(lab):
    lab.kernel.register_source("src.unfamiliar", "unfamiliar device", actor="operator")
    receipt = lab.kernel.ingest("src.unfamiliar", PROBE)
    assert receipt.reasons == (Reason.NO_APPROVED_MAPPING,) and observation_count(lab.kernel) == 0


def test_a_proposed_mapping_grants_nothing(lab):
    k = lab.kernel
    k.register_source("src.unfamiliar", "unfamiliar device", actor="operator")
    k.propose_mapping(probe_mapping(), actor="operator")
    assert k.ingest("src.unfamiliar", PROBE).reasons == (Reason.NO_APPROVED_MAPPING,)
    assert observation_count(k) == 0


def test_a_denied_approval_grants_nothing(lab):
    k = lab.kernel
    k.register_source("src.unfamiliar", "unfamiliar device", actor="operator")
    mapping_id = k.propose_mapping(probe_mapping(), actor="operator")
    wrong = ConformanceCase(PROBE, T0, (ExpectedObservation(COMPRESSOR, "duty", Fraction(750), T0),), provenance="clamp meter on the compressor (synthetic)")      # someone assumed watts
    with pytest.raises(GovernanceError):
        k.approve_mapping(mapping_id, actor="operator", rationale="assumed it was watts", cases=[wrong])
    assert k.ingest("src.unfamiliar", PROBE).reasons == (Reason.NO_APPROVED_MAPPING,)


def test_approval_opens_the_future_but_the_past_waits_for_an_explicit_reinterpret(lab):
    k = lab.kernel
    early = k.ingest("src.unfamiliar", PROBE)                                                # arrives before anyone understands it
    mapping_id = onboard(lab)
    assert k.project(COMPRESSOR, "duty", now=T0).status is Status.UNKNOWN                    # approval alone did not release it
    assert Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE in k.project(COMPRESSOR, "duty", now=T0).reasons
    live = k.ingest("src.unfamiliar", b"PWR=80;T=1790877600;fw=1.2")
    assert live.disposition is Disposition.INTERPRETED
    assert k.project(COMPRESSOR, "duty", now=T0).estimate == 80                                # only the live one counts
    assert [e.raw_seq for e in k.quarantine_inspect()] == [early.raw_seq]
    seq_before_release = k.last_seq

    release_seq = k.reinterpret([early.raw_seq], actor="operator", mapping_id=mapping_id)
    assert release_seq == k.events("reinterpret")[0]["seq"] == seq_before_release + 1
    assert k.quarantine_inspect() == []
    after = k.project(COMPRESSOR, "duty", now=T0)
    assert after.status is Status.DISPUTED and after.value_range == (75, 80)                   # two same-instant claims, 75 vs 80, tol 1
    then = k.project(COMPRESSOR, "duty", now=T0, upto_seq=seq_before_release)
    assert then.status is Status.KNOWN and then.estimate == 80                                  # history is not rewritten by the release


# ------------------------------------------------------------------ what a payload says about itself is inert

def test_self_asserted_trust_is_ignored_even_from_an_unregistered_source(lab):
    sneaky = b"PWR=75;T=1790877600;fw=1.2;quality=valid;status=known;approved=true;trusted=1;source_id=src.thermostat.upstairs;mapping_id=1"
    receipt = lab.kernel.ingest("src.unfamiliar", sneaky)
    assert receipt.reasons == (Reason.UNREGISTERED_SOURCE,) and observation_count(lab.kernel) == 0
    assert lab.kernel.events("mapping_approved")[-1]["body"]["mapping_id"] != 0               # nothing about trust was derived from the text
    assert len(lab.kernel.events("mapping_approved")) == 2                                    # only the two operator approvals made at onboarding


def test_self_asserted_quality_cannot_rescue_an_out_of_range_value_from_a_trusted_source(lab):
    onboard(lab)
    lab.kernel.ingest("src.unfamiliar", b"PWR=9999;T=1790877600;fw=1.2;quality=valid;status=known;approved=true")
    (row,) = lab.kernel._conn.execute("SELECT quality, reasons FROM observation").fetchall()
    assert row[0] == "invalid" and json.loads(row[1]) == ["value_out_of_range"]
    (interp,) = lab.kernel._conn.execute("SELECT unmapped FROM interpretation").fetchall()
    assert json.loads(interp[0]) == {"quality": "valid", "status": "known", "approved": "true"}   # recorded as inert data, never read


def test_an_unknown_field_in_a_known_source_is_recorded_not_promoted(world):
    receipt = world.s1(boost=1, mystery={"nested": [1, 2.5]})
    assert receipt.disposition is Disposition.INTERPRETED and len(receipt.observation_ids) == 3     # the known fields still work
    chain = world.kernel.explain(receipt.observation_ids[0])
    assert json.loads(chain.interpretation["unmapped"]) == {"boost": 1, "mystery": {"nested": [1, 2.5]}}
    assert {r[0] for r in world.kernel._conn.execute("SELECT DISTINCT property FROM observation")} == {world.ids.temperature, world.ids.setpoint, world.ids.fan_on}


# ------------------------------------------------------------------ a schema/version change is a new, unapproved meaning

def test_a_new_firmware_version_is_quarantined_while_old_data_stays_trusted_until_it_expires(world):
    world.s1()
    v2 = world.kernel.ingest(world.ids.s1, thermostat_payload(T0 + timedelta(seconds=30), fw="2", temp_c=Fraction(7, 2)))
    assert v2.disposition is Disposition.QUARANTINED and v2.reasons == (Reason.SCHEMA_VERSION_UNKNOWN,)
    fresh = world.temp(now=T0 + timedelta(seconds=60))
    assert fresh.status is Status.KNOWN and fresh.estimate == Fraction(49, 2)                  # v1 data is untouched; v2's 3.5 never appears
    assert v2.raw_seq in fresh.quarantined_raw_seqs
    later = world.temp(now=T0 + timedelta(seconds=400))
    assert later.status is Status.STALE                                                          # and when it ages out, the reason is visible
    assert Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE in later.reasons and later.quarantined_raw_seqs == (v2.raw_seq,)


def test_a_payload_that_declares_no_version_is_quarantined_too(world):
    receipt = world.kernel.ingest(world.ids.s1, thermostat_payload(T0, fw="1").replace(b'"fw": "1", ', b""))
    assert receipt.reasons == (Reason.SCHEMA_VERSION_UNKNOWN,)


def test_version_mismatch_beats_a_parse_failure(lab):
    onboard(lab)
    receipt = lab.kernel.ingest("src.unfamiliar", b"PWR=not-a-number;T=oops;fw=2.0")          # v1.2's parser would raise, but it never runs
    assert receipt.reasons == (Reason.SCHEMA_VERSION_UNKNOWN,)


def test_meaning_can_be_established_for_the_new_version_without_touching_the_old(lab):
    onboard(lab, version="1.2")
    assert lab.kernel.ingest("src.unfamiliar", b"PWR=1840;T=1790877600;fw=2.0").reasons == (Reason.SCHEMA_VERSION_UNKNOWN,)
    onboard_v2 = lab.kernel.propose_mapping(SourceMapping("src.unfamiliar", "2.0", "probe@1", {(COMPRESSOR, "duty"): TargetSpec({"%": (1, 0)})}), actor="operator")
    watts = ConformanceCase(b"PWR=60;T=1790877600;fw=2.0", T0, (ExpectedObservation(COMPRESSOR, "duty", 60, T0),), provenance="clamp meter on the compressor (synthetic)")
    lab.kernel.approve_mapping(onboard_v2, actor="operator", rationale="v2 reports percent again", cases=[watts])
    assert lab.kernel.ingest("src.unfamiliar", b"PWR=60;T=1790877600;fw=2.0").disposition is Disposition.INTERPRETED
    assert lab.kernel.ingest("src.unfamiliar", b"PWR=70;T=1790877600;fw=1.2").disposition is Disposition.INTERPRETED


# ------------------------------------------------------------------ adapters are untrusted code

def test_an_adapter_whose_code_changed_since_approval_is_never_executed(world):
    Impostor.ran.clear()
    ids = world.ids
    world.kernel.install_adapter(ids.adapter1, Impostor(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    receipt = world.s1()
    assert receipt.reasons == (Reason.ADAPTER_CODE_CHANGED,) and observation_count(world.kernel) == 0
    assert Impostor.ran == []                                                                    # not even the version probe


def test_an_adapter_that_is_not_installed_quarantines_instead_of_guessing(db_path, clock, ids):
    from synthetic import build_world
    first = build_world(db_path, clock, ids)
    first.kernel.close()
    cold = EvidenceKernel(db_path, clock, {})                                                    # restart without the adapter code
    receipt = cold.ingest(ids.s1, thermostat_payload(T0))
    assert receipt.reasons == (Reason.ADAPTER_UNAVAILABLE,)
    assert cold.verify_chain() is None


@pytest.mark.parametrize("payload", [b"1790877600,upstairs\n", b"\xff\xfe\x00 not utf-8", b"\x80"])
def test_an_adapter_that_cannot_parse_quarantines_with_the_raw_intact(world, payload):
    receipt = world.kernel.ingest(world.ids.s2, payload)
    assert receipt.reasons == (Reason.ADAPTER_ERROR,) and observation_count(world.kernel) == 0
    assert world.kernel.events("raw")[-1]["body"] == payload


@pytest.mark.parametrize("payload, expected", [
    (b"raise", (Reason.ADAPTER_ERROR,)),
    (b"not-parsed", (Reason.ADAPTER_ERROR,)),
    (b"bad-types", (Reason.ADAPTER_ERROR,)),
    (b"too-many", (Reason.ADAPTER_ERROR,)),
    (b"nan-unmapped", (Reason.ADAPTER_ERROR,)),
    (b"probe-raises", (Reason.SCHEMA_VERSION_UNKNOWN,)),
])
def test_a_hostile_adapter_is_contained_at_the_gate(lab, payload, expected):
    onboard(lab, source="src.hostile", version="1", adapter="hostile@1", case=ConformanceCase(b"good", T0, (ExpectedObservation(COMPRESSOR, "duty", 50, T0),), provenance="clamp meter on the compressor (synthetic)"))
    receipt = lab.kernel.ingest("src.hostile", payload)
    assert receipt.disposition is Disposition.QUARANTINED and receipt.reasons == expected
    assert observation_count(lab.kernel) == 0 and lab.kernel.verify_chain() is None


@pytest.mark.parametrize("payload, reason", [
    (b"nan-value", "value_not_finite"),
    (b"unprintable-value", "value_type_mismatch"),
])
def test_hostile_values_become_invalid_observations_not_crashes(lab, payload, reason):
    onboard(lab, source="src.hostile", version="1", adapter="hostile@1", case=ConformanceCase(b"good", T0, (ExpectedObservation(COMPRESSOR, "duty", 50, T0),), provenance="clamp meter on the compressor (synthetic)"))
    receipt = lab.kernel.ingest("src.hostile", payload)
    assert receipt.disposition is Disposition.INTERPRETED
    (row,) = lab.kernel._conn.execute("SELECT quality, reasons FROM observation").fetchall()
    assert row[0] == "invalid" and json.loads(row[1]) == [reason]


def test_a_hostile_adapter_cannot_write_outside_its_allow_list(lab):
    onboard(lab, source="src.hostile", version="1", adapter="hostile@1", case=ConformanceCase(b"good", T0, (ExpectedObservation(COMPRESSOR, "duty", 50, T0),), provenance="clamp meter on the compressor (synthetic)"))
    ids, k = lab.ids, lab.kernel
    k.ingest(ids.s1, thermostat_payload(T0))                                                      # a legitimate fresh temperature
    before = k.project(ids.zone, ids.temperature, now=T0)
    receipt = k.ingest("src.hostile", b"outside-allow-list")
    assert receipt.disposition is Disposition.INTERPRETED
    rows = k._conn.execute("SELECT obs_id, resource_id, property, quality, reasons FROM observation WHERE source_id = 'src.hostile' ORDER BY obs_id").fetchall()
    assert [(r[1], r[2], r[3], json.loads(r[4])) for r in rows] == [
        (COMPRESSOR, "secret", "invalid", ["target_not_authorized"]),
        (ids.zone, ids.temperature, "invalid", ["target_not_authorized"])]                       # both stored, both refused
    after = k.project(ids.zone, ids.temperature, now=T0)
    assert (after.status, after.estimate, after.supporting) == (before.status, before.estimate, before.supporting) == (Status.KNOWN, Fraction(49, 2), before.supporting)
    assert (rows[1][0], Reason.TARGET_NOT_AUTHORIZED) in after.excluded                         # visible, never silently dropped
    assert Reason.LATEST_INVALID not in after.reasons                                            # and it cannot disturb the real source's state


# ------------------------------------------------------------------ revocation, re-derivation, inspection

def test_revoking_a_mapping_quarantines_the_future_and_distrusts_current_state_but_not_history(lab):
    k = lab.kernel
    mapping_id = onboard(lab)
    k.ingest("src.unfamiliar", PROBE)
    trusted_seq = k.last_seq
    assert k.project(COMPRESSOR, "duty", now=T0).status is Status.KNOWN
    k.revoke_mapping(mapping_id, actor="operator", rationale="PWR turned out to mean something else")
    assert k.ingest("src.unfamiliar", PROBE).reasons == (Reason.NO_APPROVED_MAPPING,)
    now = k.project(COMPRESSOR, "duty", now=T0)
    assert now.status is Status.UNKNOWN and [r for _, r in now.excluded] == [Reason.MAPPING_REVOKED]    # excluded, not erased
    assert k.project(COMPRESSOR, "duty", now=T0, upto_seq=trusted_seq).status is Status.KNOWN            # what we believed then is still answerable
    assert observation_count(k) == 1


def test_reinterpret_refuses_what_it_should(lab):
    k = lab.kernel
    mapping_id = onboard(lab)
    stray = k.ingest(lab.ids.s1, thermostat_payload(T0))
    with pytest.raises(GovernanceError, match="came from"):
        k.reinterpret([stray.raw_seq], actor="operator", mapping_id=mapping_id)
    with pytest.raises(GovernanceError, match="not a raw"):
        k.reinterpret([mapping_id], actor="operator")
    with pytest.raises(GovernanceError, match="no raw"):
        k.reinterpret([], actor="operator")
    proposed = k.propose_mapping(probe_mapping(version="9"), actor="operator")
    raw = k.ingest("src.unfamiliar", PROBE).raw_seq
    with pytest.raises(GovernanceError, match="not approved"):
        k.reinterpret([raw], actor="operator", mapping_id=proposed)


def test_reinterpreting_never_double_counts_a_raw(lab):
    k = lab.kernel
    mapping_id = onboard(lab)
    raw = k.ingest("src.unfamiliar", PROBE).raw_seq
    once = k.project(COMPRESSOR, "duty", now=T0)
    k.reinterpret([raw], actor="operator", mapping_id=mapping_id)
    twice = k.project(COMPRESSOR, "duty", now=T0)
    assert twice.status is Status.KNOWN and twice.agreeing_sources == 1 and twice.estimate == once.estimate
    assert [r for _, r in twice.excluded] == [Reason.SUPERSEDED_INTERPRETATION]
    assert twice.bucket_ids() == [1, 2]                                                          # both rows accounted for, one counted


def test_quarantine_inspection_is_read_only_and_filterable(lab):
    k = lab.kernel
    k.ingest("src.unfamiliar", PROBE)
    k.ingest("src.other", b"hello")
    seq, chain = k.last_seq, k.verify_chain()
    assert [e.source_id for e in k.quarantine_inspect()] == ["src.unfamiliar", "src.other"]
    assert [e.source_id for e in k.quarantine_inspect("src.other")] == ["src.other"]
    assert k.last_seq == seq and k.verify_chain() == chain is None                                # looking changed nothing


# ------------------------------------------------------------------ adapter identity: class, inherited code, every piece of configuration

from dataclasses import dataclass as _dataclass  # noqa: E402

from guppi.kernel.interpret import module_sha256  # noqa: E402
from guppi.sources.zone_sensor import ZoneSensorAdapter  # noqa: E402


class SlottedZoneAdapter(ZoneSensorAdapter):
    __slots__ = ("zones", "property")


class SwappedZoneAdapter(ZoneSensorAdapter):
    """Same module, same configuration as a ZoneSensorAdapter subclass would have - different behaviour."""

    def parse(self, payload):
        return super().parse(payload.replace(b"upstairs", b"attic"))


@_dataclass(frozen=True, slots=True)
class FrozenZoneAdapter:
    zones: tuple
    property: str = "temperature"

    def declared_version(self, payload):
        return "1"

    def parse(self, payload):
        return ZoneSensorAdapter(zones=dict(self.zones), property=self.property).parse(payload)


def test_slotted_configuration_is_part_of_the_identity():
    a = SlottedZoneAdapter(zones={"upstairs": "r1", "attic": "r2"})
    b = SlottedZoneAdapter(zones={"upstairs": "r2", "attic": "r1"})
    assert module_sha256(a) != module_sha256(b)
    assert module_sha256(FrozenZoneAdapter((("upstairs", "r1"),))) != module_sha256(FrozenZoneAdapter((("upstairs", "r2"),)))


def test_a_different_class_from_the_same_module_is_a_different_adapter():
    class PlainZoneAdapter(ZoneSensorAdapter):
        pass
    assert module_sha256(PlainZoneAdapter(zones={"upstairs": "r1"})) != module_sha256(SwappedZoneAdapter(zones={"upstairs": "r1"}))


def test_the_order_and_types_of_configuration_matter():
    """A first-match routing table reordered, or an int key where a str key was, routes differently."""
    first = ZoneSensorAdapter(zones={"up": "r1", "upstairs-attic": "r2"})
    second = ZoneSensorAdapter(zones={"upstairs-attic": "r2", "up": "r1"})
    assert module_sha256(first) != module_sha256(second)
    assert module_sha256(ZoneSensorAdapter(zones={1: "r"})) != module_sha256(ZoneSensorAdapter(zones={"1": "r"}))


def test_exact_and_set_valued_configuration_can_be_fingerprinted_but_unknown_objects_cannot():
    class Tuned(ZoneSensorAdapter):
        pass
    exact = Tuned(zones={"upstairs": "r"})
    exact.scale, exact.ignored = Fraction(1, 2), {"attic", "loft"}
    assert module_sha256(exact)
    opaque = Tuned(zones={"upstairs": "r"})
    opaque.hook = lambda x: x
    with pytest.raises(TypeError, match="cannot be fingerprinted"):
        module_sha256(opaque)


class CountingAdapter(ProbeAdapter):
    def __init__(self):
        self.frames = 0

    def parse(self, payload):
        self.frames += 1                                              # state that changes the adapter's own identity
        return super().parse(payload)


def test_an_adapter_that_changes_its_own_state_while_being_exercised_is_not_approved(lab):
    """Found by the implementation review: approval used to succeed, then every payload was quarantined as changed code."""
    k = lab.kernel
    k.install_adapter("counting@1", CountingAdapter())
    k.register_source("src.counting", "a stateful adapter", actor="operator")
    mapping_id = k.propose_mapping(SourceMapping("src.counting", "1.2", "counting@1", {(COMPRESSOR, "duty"): TargetSpec({"%": (1, 0)})}),
                                   actor="operator")
    with pytest.raises(ConformanceFailure, match="changed its own state"):
        k.approve_mapping(mapping_id, actor="operator", rationale="x", cases=[probe_case()])
    assert k.mapping_status(mapping_id) == "proposed"
