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
    ))


def zone_sensor_case(ids: Ids, at: datetime = T0) -> ConformanceCase:
    """75.2 F is exactly 24 C."""
    return ConformanceCase(zone_line(at, "75.2", "F"), at, (ExpectedObservation(ids.zone, ids.temperature, 24, at),))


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


def build_world(db_path: str | Path, clock: FakeClock | None = None, ids: Ids = CANONICAL) -> World:
    clock = clock or FakeClock()
    adapters = {
        ids.adapter1: ThermostatAdapter(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on, unit=ids.canonical_unit),
        ids.adapter2: ZoneSensorAdapter(zones={"upstairs": ids.zone}, property=ids.temperature),
    }
    kernel = EvidenceKernel(db_path, clock, adapters)
    world = World(kernel, ids, clock)
    kernel.register_resource(zone_spec(ids), actor="operator")
    for source_id, description in ((ids.s1, "synthetic thermostat"), (ids.s2, "synthetic zone sensor")):
        kernel.register_source(source_id, description, actor="operator")
    for key, mapping, case in (("s1", thermostat_mapping(ids), thermostat_case(ids)), ("s2", zone_sensor_mapping(ids), zone_sensor_case(ids))):
        mapping_id = kernel.propose_mapping(mapping, actor="operator")
        kernel.approve_mapping(mapping_id, actor="operator", rationale="reference readings reproduced", cases=[case])
        world.mapping_ids[key] = mapping_id
    return world
