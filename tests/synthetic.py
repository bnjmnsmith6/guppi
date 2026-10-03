"""Deterministic test doubles: a fake clock, two synthetic devices, and a ``World`` that onboards them.

No wall clock, no unseeded randomness, no network.  The two known sources are onboarded through exactly
the same register -> propose -> approve path any other source would use; the kernel has no notion of "known".

``CANONICAL`` and ``PERMUTED`` give the same world two different vocabularies (ids, property names, canonical
unit).  Running kernel tests under both catches any source-specific knowledge hard-coded into the kernel.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

from guppi.kernel import (
    ConformanceCase, EvidenceKernel, ExpectedObservation, PropertySpec, ResourceSpec, SourceMapping, TargetSpec,
)
from guppi.sources.thermostat import ThermostatAdapter
from guppi.sources.zone_sensor import ZoneSensorAdapter

T0 = datetime(2026, 10, 1, 18, 0, 0, tzinfo=timezone.utc)        # 1790877600 epoch seconds


class FakeClock:
    """Callable clock the kernel is injected with; tests move time explicitly."""

    def __init__(self, start: datetime = T0):
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta) -> datetime:
        self.now += timedelta(**delta)
        return self.now

    def set(self, when: datetime) -> datetime:
        self.now = when
        return self.now


def iso(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Ids:
    zone: str
    resource_type: str
    temperature: str
    setpoint: str
    fan_on: str
    canonical_unit: str
    s1: str                  # thermostat source id
    s2: str                  # zone-sensor source id
    adapter1: str
    adapter2: str


CANONICAL = Ids("hvac.zone.upstairs", "hvac.zone", "temperature", "setpoint", "fan_on", "Cel",
                "src.thermostat.upstairs", "src.zone_sensor.upstairs", "thermostat@1", "zone_sensor@1")
PERMUTED = Ids("q9.r4", "kind7", "widget", "gadget", "flag", "zz", "xx-17", "yy-23", "a1", "a2")


# --------------------------------------------------------------------------- the two synthetic devices

def thermostat_payload(at: datetime, *, temp_c: Any = Fraction(49, 2), setpoint_c: Any = 22, fan_on: Any = False,
                       fw: str = "1", omit: tuple[str, ...] = (), **extra: Any) -> bytes:
    doc: dict[str, Any] = {"device": "tstat-up", "fw": fw, "ts": iso(at), "temp_c": float(temp_c) if isinstance(temp_c, Fraction) else temp_c,
                           "setpoint_c": setpoint_c, "fan_on": fan_on, **extra}
    for key in omit:
        doc.pop(key, None)
    return json.dumps(doc).encode()


def zone_line(at: datetime | None, value: Any, unit: str = "F", zone: str = "upstairs") -> bytes:
    epoch = "" if at is None else str(int(at.timestamp()))
    return f"{epoch},{zone},{value},{unit}\n".encode()


# --------------------------------------------------------------------------- declarations for the two known sources

def zone_spec(ids: Ids) -> ResourceSpec:
    return ResourceSpec(ids.zone, ids.resource_type, "Upstairs zone", {
        ids.temperature: PropertySpec("number", ids.canonical_unit, lo=-40, hi=85, tolerance=Fraction(1, 2), max_ttl_seconds=600),
        ids.setpoint: PropertySpec("number", ids.canonical_unit, lo=5, hi=35, tolerance=0, max_ttl_seconds=3600),
        ids.fan_on: PropertySpec("boolean", max_ttl_seconds=300),
    })


def thermostat_mapping(ids: Ids) -> SourceMapping:
    celsius = {ids.canonical_unit: (1, 0)}
    return SourceMapping(ids.s1, "1", ids.adapter1, {
        (ids.zone, ids.temperature): TargetSpec(celsius, ttl_seconds=300),
        (ids.zone, ids.setpoint): TargetSpec(celsius),
        (ids.zone, ids.fan_on): TargetSpec({}, ttl_seconds=300),
    })


def zone_sensor_mapping(ids: Ids) -> SourceMapping:
    return SourceMapping(ids.s2, "1", ids.adapter2, {
        (ids.zone, ids.temperature): TargetSpec({"F": (Fraction(5, 9), Fraction(-160, 9)), "C": (1, 0)}, ttl_seconds=600),
    })


def thermostat_case(ids: Ids, at: datetime = T0) -> ConformanceCase:
    """Independently known values: a reference thermometer read 24.5 C, the dial said 22, the fan was off."""
    return ConformanceCase(thermostat_payload(at), at, (
        ExpectedObservation(ids.zone, ids.temperature, Fraction(49, 2), at),
        ExpectedObservation(ids.zone, ids.setpoint, 22, at),
        ExpectedObservation(ids.zone, ids.fan_on, False, at),
    ), provenance="reference thermometer beside the thermostat (synthetic)")


def thermostat_cases(ids: Ids, at: datetime = T0) -> list[ConformanceCase]:
    """The fan is a boolean: each of its two states is a meaning of its own, so each needs independently known values."""
    fan_running = ConformanceCase(thermostat_payload(at, fan_on=True), at, (
        ExpectedObservation(ids.zone, ids.temperature, Fraction(49, 2), at),
        ExpectedObservation(ids.zone, ids.setpoint, 22, at),
        ExpectedObservation(ids.zone, ids.fan_on, True, at),
    ), provenance="reference thermometer beside the thermostat; fan heard running (synthetic)")
    return [thermostat_case(ids, at), fan_running]


def zone_sensor_case(ids: Ids, at: datetime = T0) -> ConformanceCase:
    """75.2 F is exactly 24 C."""
    return ConformanceCase(zone_line(at, "75.2", "F"), at, (ExpectedObservation(ids.zone, ids.temperature, 24, at),), provenance="reference thermometer beside the zone sensor (synthetic)")


def zone_sensor_cases(ids: Ids, at: datetime = T0) -> list[ConformanceCase]:
    """The sensor reports in either unit, so each unit's conversion needs its own independently known values - two for
    Fahrenheit, whose conversion has an offset (one reading cannot fix both scale and offset)."""
    celsius = ConformanceCase(zone_line(at, "21.5", "C"), at, (ExpectedObservation(ids.zone, ids.temperature, Fraction(43, 2), at),),
                              provenance="reference thermometer beside the zone sensor, sensor set to Celsius (synthetic)")
    cooler = ConformanceCase(zone_line(at, "68", "F"), at, (ExpectedObservation(ids.zone, ids.temperature, 20, at),),
                             provenance="reference thermometer beside the zone sensor, room cooled (synthetic)")
    return [zone_sensor_case(ids, at), celsius, cooler]


@dataclass
class World:
    kernel: EvidenceKernel
    ids: Ids
    clock: FakeClock
    mapping_ids: dict[str, int] = field(default_factory=dict)

    # convenience senders -----------------------------------------------------------------
    def s1(self, at: datetime | None = None, **kw: Any):
        return self.kernel.ingest(self.ids.s1, thermostat_payload(self.clock.now if at is None else at, **kw))

    def s2(self, value: Any, unit: str = "F", at: datetime | None = None, *, stamp: bool = True, zone: str = "upstairs"):
        when = (self.clock.now if at is None else at) if stamp else None
        return self.kernel.ingest(self.ids.s2, zone_line(when, value, unit, zone))

    def temp(self, **kw: Any):
        return self.kernel.project(self.ids.zone, self.ids.temperature, now=kw.pop("now", self.clock.now), **kw)


def add_thermostat_clone(world: World, source_id: str) -> int:
    """Another physical thermostat on the same zone: same wire format, its own identity, onboarded the ordinary way."""
    ids, k, ref = world.ids, world.kernel, f"clone:{source_id}"
    k.install_adapter(ref, ThermostatAdapter(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit))
    k.register_source(source_id, "synthetic thermostat clone", actor="operator")
    mapping_id = k.propose_mapping(SourceMapping(source_id, "1", ref, thermostat_mapping(ids).targets), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="same device model as the reference thermostat", cases=thermostat_cases(ids))
    return mapping_id


def add_estimate_source(world: World, source_id: str) -> int:
    """A model-based source whose mapping declares its values to be estimates, not measurements."""
    ids, k, ref = world.ids, world.kernel, f"estimator:{source_id}"
    k.install_adapter(ref, ZoneSensorAdapter(zones={"upstairs": ids.zone}, property=ids.temperature))
    k.register_source(source_id, "synthetic temperature estimator", actor="operator")
    targets = {(ids.zone, ids.temperature): TargetSpec({"F": (Fraction(5, 9), Fraction(-160, 9)), "C": (1, 0)}, ttl_seconds=600, basis="estimated")}
    mapping_id = k.propose_mapping(SourceMapping(source_id, "1", ref, targets), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="estimator reproduces the reference readings", cases=zone_sensor_cases(ids))
    return mapping_id


def send(world: World, source_id: str, *, at: datetime | None = None, **kw: Any):
    """Thermostat-format payload from any thermostat-style source (S1 or a clone)."""
    return world.kernel.ingest(source_id, thermostat_payload(world.clock.now if at is None else at, **kw))


def send_line(world: World, source_id: str, value: Any, unit: str = "F", *, at: datetime | None = None):
    """Zone-sensor-format payload from any zone-sensor-style source (S2 or an estimator)."""
    return world.kernel.ingest(source_id, zone_line(world.clock.now if at is None else at, value, unit))


def world_adapters(ids: Ids = CANONICAL) -> dict:
    """The two known sources' adapters, exactly as the operator installs them (same code and configuration, same fingerprints)."""
    return {
        ids.adapter1: ThermostatAdapter(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit),
        ids.adapter2: ZoneSensorAdapter(zones={"upstairs": ids.zone}, property=ids.temperature),
    }


def build_world(db_path: str | Path, clock: FakeClock | None = None, ids: Ids = CANONICAL) -> World:
    clock = clock or FakeClock()
    kernel = EvidenceKernel(db_path, clock, world_adapters(ids))
    world = World(kernel, ids, clock)
    kernel.register_resource(zone_spec(ids), actor="operator")
    for source_id, description in ((ids.s1, "synthetic thermostat"), (ids.s2, "synthetic zone sensor")):
        kernel.register_source(source_id, description, actor="operator")
    for key, mapping, cases in (("s1", thermostat_mapping(ids), thermostat_cases(ids)), ("s2", zone_sensor_mapping(ids), zone_sensor_cases(ids))):
        mapping_id = kernel.propose_mapping(mapping, actor="operator")
        kernel.approve_mapping(mapping_id, actor="operator", rationale="reference readings reproduced", cases=cases)
        world.mapping_ids[key] = mapping_id
    return world
