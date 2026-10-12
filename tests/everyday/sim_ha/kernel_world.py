"""The kernel harness for the three Everyday resources (T5): registers resources, sources, mappings and conformance cases through the
ordinary governance path, and routes the simulator's reports into the kernel.  The core never ingests; this harness does (design 2.2).

A rig is written per resource as (hub profile, probe present).  Profiles: 'push', 'poll', 'opt', 'ir' for a hub source, 'none' for no
hub source at all.  A measured hub mapping is for push/poll; optimistic and infrared hubs are declared estimates."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

from guppi.everyday.contract import Bindings, Capability, ProvenanceClass, ResourceBinding, Role
from guppi.everyday.evidence_policy import EvidencePolicy
from guppi.kernel import (
    ConformanceCase, EvidenceKernel, ExpectedObservation, PropertySpec, ResourceSpec, SourceMapping, TargetSpec,
)
from guppi.sources.ha_sim import HaStateAdapter
from guppi.sources.ha_sim_commands import HaCommandTranslator
from guppi.sources.ha_sim_probe import ProbeAdapter
from sim_ha.world import LOCK_STATES, Device, HubEntity, SimWorld, iso

TTL = 120
T_CONF = datetime(2026, 9, 1, 12, 0, 0, tzinfo=timezone.utc)          # when the independently known values were observed (synthetic)


@dataclass(frozen=True)
class EdIds:
    """Every identifier the core is configured with; PERMUTED renames all of them (boundary test 8 / F5)."""
    tv: str
    tv_power: str
    tv_input: str
    lamp: str
    lamp_power: str
    lock: str
    lock_state: str
    on: str
    off: str
    slots: tuple[str, str, str]
    hub_prefix: str
    probe_prefix: str
    lamp_entity: str = "light.living_room_lamp"
    tv_entity: str = "media_player.living_room_tv"
    lock_entity: str = "lock.front_door"

    def hub_source(self, name: str) -> str:
        return f"{self.hub_prefix}.{name}"

    def probe_source(self, name: str) -> str:
        return f"{self.probe_prefix}.{name}"


CANONICAL = EdIds("living_room.tv", "power", "input", "living_room.lamp", "power", "front_door.lock", "state", "on", "off",
                  ("input_1", "input_2", "input_3"), "hub", "probe")
PERMUTED = EdIds("q9.r4", "widget", "gadget", "k2.m7", "flag", "z1.w3", "cond", "p_on", "p_off", ("slot_a", "slot_b", "slot_c"), "xx", "yy",
                 lamp_entity="light.x_lamp", tv_entity="media_player.x_tv", lock_entity="lock.x_door")


def resources(ids: EdIds) -> list[ResourceSpec]:
    return [
        ResourceSpec(ids.tv, "tv", "Living-room TV", {
            ids.tv_power: PropertySpec("enum", enum_values=(ids.on, ids.off), max_ttl_seconds=TTL),
            ids.tv_input: PropertySpec("enum", enum_values=ids.slots, max_ttl_seconds=TTL)}),
        ResourceSpec(ids.lamp, "lamp", "Living-room lamp", {ids.lamp_power: PropertySpec("boolean", max_ttl_seconds=TTL)}),
        ResourceSpec(ids.lock, "lock", "Front-door lock", {ids.lock_state: PropertySpec("enum", enum_values=LOCK_STATES, max_ttl_seconds=TTL)}),
    ]


def bindings(ids: EdIds, supported: frozenset | None = None) -> Bindings:
    labels = {"on": ids.on, "off": ids.off}
    return Bindings({
        Role.TV_POWER: ResourceBinding(ids.tv, ids.tv_power, labels),
        Role.TV_INPUT: ResourceBinding(ids.tv, ids.tv_input, dict(zip(("input_1", "input_2", "input_3"), ids.slots))),
        Role.LAMP_POWER: ResourceBinding(ids.lamp, ids.lamp_power, {"on": True, "off": False}),
        Role.LOCK_STATE: ResourceBinding(ids.lock, ids.lock_state),
    }, supported if supported is not None else frozenset(Capability))


# --------------------------------------------------------------------------- payload builders (the hub's and the probe's wire formats)

def hub_doc(entity_id: str, state: str, at: datetime, **attributes: Any) -> bytes:
    import json
    return json.dumps({"entity_id": entity_id, "state": state, "attributes": {"assumed_state": False, **attributes},
                       "last_reported": iso(at), "context": {"id": "conf"}}).encode()


def probe_doc(at: datetime, **fields: Any) -> bytes:
    import json
    return json.dumps({"fw": "1", "ts": iso(at), **fields}).encode()


def _case(payload: bytes, *expect: ExpectedObservation, why: str) -> ConformanceCase:
    return ConformanceCase(payload, T_CONF + timedelta(seconds=1), tuple(expect), provenance=why)


def _obs(res: str, prop: str, value: Any) -> ExpectedObservation:
    return ExpectedObservation(res, prop, value, T_CONF)


# --------------------------------------------------------------------------- one rig = adapters, mappings and cases per source

@dataclass
class SourceSpec:
    source_id: str
    adapter_ref: str
    adapter: Any
    mapping: SourceMapping
    cases: list[ConformanceCase]
    provenance: ProvenanceClass
    stream: tuple[str, str]                     # ('hub', entity id) | ('probe', probe id)


def _hub_sources(ids: EdIds, name: str, profile: str) -> SourceSpec:
    basis = "measured" if profile in ("push", "poll") else "estimated"
    source_id, ref = ids.hub_source(name), f"ha-{name}-hub@1"
    if name == "lamp":
        adapter = HaStateAdapter(kind="lamp", entity_id=ids.lamp_entity, resource_id=ids.lamp, properties={"power": ids.lamp_power})
        targets = {(ids.lamp, ids.lamp_power): TargetSpec({}, ttl_seconds=TTL, basis=basis)}
        cases = [_case(hub_doc(ids.lamp_entity, st, T_CONF), _obs(ids.lamp, ids.lamp_power, v), why=f"lamp seen {st} (synthetic reference)")
                 for st, v in (("on", True), ("off", False))]
        entity = ids.lamp_entity
    elif name == "tv":
        adapter = HaStateAdapter(kind="tv", entity_id=ids.tv_entity, resource_id=ids.tv, properties={"power": ids.tv_power, "input": ids.tv_input})
        targets = {(ids.tv, ids.tv_power): TargetSpec({}, ttl_seconds=TTL, basis=basis, codes={"on": ids.on, "off": ids.off}),
                   (ids.tv, ids.tv_input): TargetSpec({}, ttl_seconds=TTL, basis=basis,
                                                      codes={f"HDMI {i + 1}": slot for i, slot in enumerate(ids.slots)})}
        cases = [_case(hub_doc(ids.tv_entity, "on", T_CONF, source=f"HDMI {i + 1}"), _obs(ids.tv, ids.tv_power, ids.on),
                       _obs(ids.tv, ids.tv_input, slot), why=f"TV seen on, input {i + 1} (synthetic reference)") for i, slot in enumerate(ids.slots)]
        cases.append(_case(hub_doc(ids.tv_entity, "off", T_CONF), _obs(ids.tv, ids.tv_power, ids.off), why="TV seen off (synthetic reference)"))
        entity = ids.tv_entity
    else:
        adapter = HaStateAdapter(kind="lock", entity_id=ids.lock_entity, resource_id=ids.lock, properties={"state": ids.lock_state})
        targets = {(ids.lock, ids.lock_state): TargetSpec({}, ttl_seconds=TTL, basis=basis, codes={s: s for s in LOCK_STATES})}
        cases = [_case(hub_doc(ids.lock_entity, s, T_CONF), _obs(ids.lock, ids.lock_state, s), why=f"lock seen {s} (synthetic reference)")
                 for s in LOCK_STATES]
        entity = ids.lock_entity
    return SourceSpec(source_id, ref, adapter, SourceMapping(source_id, "ha-state-1", ref, targets), cases, ProvenanceClass.HUB_REPORTED, ("hub", entity))


def _probe_source(ids: EdIds, name: str) -> SourceSpec:
    source_id, ref = ids.probe_source(name), f"ha-{name}-probe@1"
    if name == "lamp":
        adapter = ProbeAdapter(kind="lamp", resource_id=ids.lamp, properties={"power": ids.lamp_power})
        targets = {(ids.lamp, ids.lamp_power): TargetSpec({}, ttl_seconds=TTL)}
        cases = [_case(probe_doc(T_CONF, on=v), _obs(ids.lamp, ids.lamp_power, v), why=f"plug draw with the lamp {st} (synthetic reference)")
                 for st, v in (("lit", True), ("dark", False))]
    else:
        adapter = ProbeAdapter(kind="tv", resource_id=ids.tv, properties={"power": ids.tv_power, "input": ids.tv_input})
        targets = {(ids.tv, ids.tv_power): TargetSpec({}, ttl_seconds=TTL, codes={"on": ids.on, "off": ids.off}),
                   (ids.tv, ids.tv_input): TargetSpec({}, ttl_seconds=TTL, codes={f"hdmi_{i + 1}": slot for i, slot in enumerate(ids.slots)})}
        cases = [_case(probe_doc(T_CONF, power="on", input=f"hdmi_{i + 1}"), _obs(ids.tv, ids.tv_power, ids.on), _obs(ids.tv, ids.tv_input, slot),
                       why=f"TV beacon on, input {i + 1} (synthetic reference)") for i, slot in enumerate(ids.slots)]
        cases.append(_case(probe_doc(T_CONF, power="off", input="hdmi_1"), _obs(ids.tv, ids.tv_power, ids.off), _obs(ids.tv, ids.tv_input, ids.slots[0]),
                           why="TV beacon off (synthetic reference)"))
    return SourceSpec(source_id, ref, adapter, SourceMapping(source_id, "1", ref, targets), cases, ProvenanceClass.PROBE_MEASURED, ("probe", f"probe-{name}"))


@dataclass
class KernelWorld:
    kernel: EvidenceKernel
    ids: EdIds
    sim: SimWorld
    policy: EvidencePolicy
    sources: dict[str, SourceSpec] = field(default_factory=dict)
    routes: dict[tuple[str, str], str] = field(default_factory=dict)
    unrouted: list[tuple[str, str]] = field(default_factory=list)

    UNROUTED_SOURCE = "ha.unrouted"                 # never registered: whatever reaches it is quarantined

    def route(self, kind: str, stream: str, payload: bytes) -> None:
        source = self.routes.get((kind, stream))
        if source is None:
            self.unrouted.append((kind, stream))
            source = self.UNROUTED_SOURCE
        self.kernel.ingest(source, payload)

    def source_for(self, kind: str, name: str) -> str:
        return self.ids.hub_source(name) if kind == "hub" else self.ids.probe_source(name)


def build(db_path: Path, clock, ids: EdIds, rigs: Mapping[str, tuple[str, bool]], *, sim: SimWorld | None = None) -> KernelWorld:
    """`rigs` maps 'lamp' | 'tv' | 'lock' to (hub profile, probe present).  Also builds the simulated devices and entities to match."""
    sim = sim or SimWorld(clock)
    specs: dict[str, SourceSpec] = {}
    for name, (profile, has_probe) in rigs.items():
        if profile != "none":
            specs[f"hub-{name}"] = _hub_sources(ids, name, profile)
        if has_probe:
            specs[f"probe-{name}"] = _probe_source(ids, name)
    kernel = EvidenceKernel(db_path, clock, {s.adapter_ref: s.adapter for s in specs.values()})
    for spec in resources(ids):
        kernel.register_resource(spec, actor="operator")
    policy = EvidencePolicy()
    world = KernelWorld(kernel, ids, sim, policy, specs)
    for spec in specs.values():
        kernel.register_source(spec.source_id, "synthetic Everyday source", actor="operator")
        mapping_id = kernel.propose_mapping(spec.mapping, actor="operator")
        kernel.approve_mapping(mapping_id, actor="operator", rationale="independently known values reproduced", cases=spec.cases)
        world.routes[spec.stream] = spec.source_id
        for resource_id, _ in spec.mapping.targets:
            policy.declare(resource_id, spec.source_id, spec.provenance)
    devices = {"lamp": Device("lamp", {"on": False}), "tv": Device("tv", {"power": "off", "input": "input_1"}),
               "lock": Device("lock", {"state": "locked"})}
    entity_ids = {"lamp": ids.lamp_entity, "tv": ids.tv_entity, "lock": ids.lock_entity}
    for name, (profile, has_probe) in rigs.items():
        device = sim.add_device(name, devices[name])
        sim.add_entity(HubEntity(entity_ids[name], device, profile))        # the entity exists in Home Assistant whether or not GUPPI has a source for it
        if has_probe:
            sim.add_probe(f"probe-{name}", device)
    sim.sink = world.route
    return world


def translator(ids: EdIds) -> HaCommandTranslator:
    return HaCommandTranslator(tv_entity=ids.tv_entity, lamp_entity=ids.lamp_entity,
                               tv_sources=dict(zip(("input_1", "input_2", "input_3"), ("HDMI 1", "HDMI 2", "HDMI 3"))))
