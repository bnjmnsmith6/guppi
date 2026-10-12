"""The simulator: a discrete-event world on a fake clock.  Every service call it receives is recorded, including refused ones."""
from __future__ import annotations

import heapq
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from guppi.sources.ha_sim_commands import TransportHttpError, TransportLost, TransportRefused

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
LOCK_STATES = ("locked", "unlocked", "locking", "unlocking", "jammed", "open", "opening")


def iso(moment: datetime) -> str:
    return moment.isoformat()


def _us(moment: datetime) -> int:
    return (moment - _EPOCH) // timedelta(microseconds=1)


# --------------------------------------------------------------------------- layer 1: what the device really is

@dataclass
class Device:
    kind: str                                  # 'lamp' | 'tv' | 'lock'
    truth: dict[str, Any]
    obeys: bool = True                         # a device that ignores commands is the interesting one
    obey_delay_s: float = 0.0

    def hub_state(self) -> tuple[str, dict[str, Any]]:
        if self.kind == "lamp":
            return ("on" if self.truth["on"] else "off"), {}
        if self.kind == "tv":
            attrs = {"source": f"HDMI {self.truth['input'][-1]}"} if self.truth["power"] == "on" else {}
            return self.truth["power"], attrs
        return self.truth["state"], {}

    def probe_payload(self, event_time: datetime) -> dict[str, Any]:
        base = {"fw": "1", "ts": iso(event_time)}
        if self.kind == "lamp":
            return {**base, "on": self.truth["on"]}
        return {**base, "power": self.truth["power"], "input": f"hdmi_{self.truth['input'][-1]}"}


# --------------------------------------------------------------------------- layer 2: the hub's state machine

@dataclass
class HubEntity:
    entity_id: str
    device: Device
    profile: str                               # 'push' | 'poll' | 'opt' | 'ir'
    state: str = "unknown"
    attributes: dict[str, Any] = field(default_factory=dict)
    assumed: bool = False
    exists: bool = True
    relay_delay_s: float = 1.0                 # push/poll: how long after the device changed the hub reports it
    echo_delay_s: float | None = 1.0           # opt/ir: how long after a call the hub reports the commanded value (None: never)


@dataclass(frozen=True)
class Call:
    at: datetime
    domain: str
    service: str
    entity_id: str
    data: dict
    result: str                                # ok | refused | lost | http_500 | unknown_entity


Sink = Callable[[str, str, bytes], None]       # (stream kind 'hub'|'probe', stream id, payload bytes)


class SimWorld:
    def __init__(self, clock):
        self.clock = clock
        self.devices: dict[str, Device] = {}
        self.entities: dict[str, HubEntity] = {}
        self.probes: dict[str, Device] = {}          # probe id -> the device it measures
        self.calls: list[Call] = []
        self.probe_log: list[dict] = []              # every probe emission, with the device's real state at that moment (the test oracle)
        self.sink: Sink = lambda kind, stream, payload: None
        self._queue: list[tuple[int, int, Callable[[], None]]] = []
        self._n = 0
        self._fault: tuple[str, bool] | None = None
        self.sockets_opened = 0                      # the simulator opens none; asserted by the network tests

    # ----- building the world
    def add_device(self, name: str, device: Device) -> Device:
        self.devices[name] = device
        return device

    def add_entity(self, entity: HubEntity) -> HubEntity:
        entity.state, entity.attributes = entity.device.hub_state()
        self.entities[entity.entity_id] = entity
        return entity

    def add_probe(self, probe_id: str, device: Device) -> None:
        self.probes[probe_id] = device

    # ----- time
    def at(self, when: datetime, fn: Callable[[], None]) -> None:
        self._n += 1
        heapq.heappush(self._queue, (_us(when), self._n, fn))

    def run_until(self, until: datetime) -> None:
        """Deliver every scheduled event up to and including `until`, in time order, with the clock at each event's time."""
        limit = _us(until)
        while self._queue and self._queue[0][0] <= limit:
            t_us, _, fn = heapq.heappop(self._queue)
            self.clock.set(_EPOCH + timedelta(microseconds=t_us))
            fn()
        self.clock.set(until)

    # ----- emitting what the hub and the probe say
    def _hub_payload(self, entity: HubEntity, event_time: datetime) -> bytes:
        doc = {"entity_id": entity.entity_id, "state": entity.state,
               "attributes": {**entity.attributes, "assumed_state": entity.assumed},
               "last_reported": iso(event_time), "context": {"id": "sim", "user_id": None}}
        return json.dumps(doc).encode()

    def emit_hub(self, entity_id: str, event_time: datetime | None = None) -> None:
        entity = self.entities[entity_id]
        self.sink("hub", entity_id, self._hub_payload(entity, event_time or self.clock()))

    def emit_probe(self, probe_id: str, event_time: datetime | None = None, *, override: dict | None = None) -> None:
        device = self.probes[probe_id]
        doc = device.probe_payload(event_time or self.clock())
        if override:
            doc.update(override)
        self.probe_log.append({"probe": probe_id, "receipt": self.clock(), "doc": dict(doc), "truth": dict(device.truth), "injected": bool(override)})
        self.sink("probe", probe_id, json.dumps(doc).encode())

    # ----- the scripted world (all times absolute)
    def hub_reports(self, entity_id: str, when: datetime, *, event_time: datetime | None = None) -> None:
        """The hub reports its current state at `when` (refresh, snapshot, or a cached report if `event_time` is earlier)."""
        self.at(when, lambda: self.emit_hub(entity_id, event_time))

    def hub_reports_truth(self, entity_id: str, when: datetime, *, event_time: datetime | None = None) -> None:
        """An eager integration: the hub adopts the device's current state and reports it."""
        def go() -> None:
            e = self.entities[entity_id]
            e.state, e.attributes = e.device.hub_state()
            e.assumed = False
            self.emit_hub(entity_id, event_time)
        self.at(when, go)

    def probe_reports_truth(self, probe_id: str, when: datetime, *, event_time: datetime | None = None, override: dict | None = None) -> None:
        self.at(when, lambda: self.emit_probe(probe_id, event_time, override=override))

    def probe_says(self, probe_id: str, when: datetime, **fields: Any) -> None:
        """A raw probe report with the given fields (a bad reading, or a forged one)."""
        self.at(when, lambda: self.emit_probe(probe_id, override=fields))

    def forge_hub(self, entity_id: str, when: datetime, state: str, **attributes: Any) -> None:
        """POST /api/states: the hub's state machine is overwritten.  DeviceTruth and the probe are untouched."""
        def go() -> None:
            e = self.entities[entity_id]
            e.state, e.attributes, e.assumed = state, dict(attributes), False
            self.emit_hub(entity_id)
        self.at(when, go)

    hub_says = forge_hub          # an eager integration reporting a state the device has not reached is, to the state machine, the same thing

    def device_changes(self, name: str, when: datetime, **truth: Any) -> None:
        self.at(when, lambda: self._truth_changes(self.devices[name], truth))

    def hub_raw(self, entity_id: str, when: datetime, payload: bytes) -> None:
        self.at(when, lambda: self.sink("hub", entity_id, payload))

    def not_found(self, entity_id: str, when: datetime) -> None:
        """The entity is removed: a state query now returns HA's 404 body."""
        def go() -> None:
            self.entities[entity_id].exists = False
            self.sink("hub", entity_id, json.dumps({"message": "Entity not found."}).encode())
        self.at(when, go)

    def rename_entity(self, old: str, new: str, when: datetime) -> None:
        """The hub renames the entity: the old id goes quiet, and the new id starts reporting."""
        def go() -> None:
            e = self.entities.pop(old)
            e.entity_id = new
            self.entities[new] = e
            self.sink("hub", new, self._hub_payload(e, self.clock()))
        self.at(when, go)

    def fail_next_call(self, mode: str, *, reaches_device: bool = False) -> None:
        assert mode in ("refused", "lost", "http_500")
        self._fault = (mode, reaches_device)

    # ----- the device obeys (or not)
    def _truth_changes(self, device: Device, truth: dict[str, Any]) -> None:
        before = dict(device.truth)
        device.truth.update(truth)
        if device.truth == before:
            return
        for entity in self.entities.values():
            if entity.device is device and entity.profile in ("push", "poll"):
                self.at(self.clock() + timedelta(seconds=entity.relay_delay_s), lambda e=entity: self._relay(e))

    def _relay(self, entity: HubEntity) -> None:
        entity.state, entity.attributes = entity.device.hub_state()
        entity.assumed = False
        self.emit_hub(entity.entity_id)

    def _echo(self, entity: HubEntity, state: str, attributes: dict[str, Any]) -> None:
        entity.state, entity.attributes, entity.assumed = state, attributes, True
        self.emit_hub(entity.entity_id)

    # ----- the service endpoint (the only thing GUPPI's actuator can reach)
    def call_service(self, domain: str, service: str, entity_id: str, data: dict) -> list:
        now = self.clock()
        fault, self._fault = self._fault, None
        entity = self.entities.get(entity_id)
        if fault and fault[0] == "refused":
            self.calls.append(Call(now, domain, service, entity_id, dict(data), "refused"))
            raise TransportRefused("connection refused")
        if fault and fault[0] == "http_500":
            self.calls.append(Call(now, domain, service, entity_id, dict(data), "http_500"))
            raise TransportHttpError(500)
        reach = fault is None or fault[1]
        result = "ok" if fault is None else "lost"
        if entity is None or not entity.exists:
            result = "unknown_entity" if fault is None else result          # real HA ignores a call for an entity it does not have
        self.calls.append(Call(now, domain, service, entity_id, dict(data), result))
        if entity is not None and entity.exists and reach:
            self._apply(entity, domain, service, data)
        if fault and fault[0] == "lost":
            raise TransportLost("connection lost during the call")
        return []

    def _apply(self, entity: HubEntity, domain: str, service: str, data: dict) -> None:
        device = entity.device
        change: dict[str, Any] | None = None
        commanded: tuple[str, dict[str, Any]] | None = None
        if domain == "light" and service in ("turn_on", "turn_off"):
            change = {"on": service == "turn_on"}
            commanded = ("on" if change["on"] else "off", {})
        elif domain == "media_player" and service in ("turn_on", "turn_off"):
            change = {"power": "on" if service == "turn_on" else "off"}
            commanded = (change["power"], {"source": f"HDMI {device.truth['input'][-1]}"} if change["power"] == "on" else {})
        elif domain == "media_player" and service == "select_source" and device.truth["power"] == "on":
            name = str(data.get("source", ""))
            if name in ("HDMI 1", "HDMI 2", "HDMI 3"):
                change = {"input": f"input_{name[-1]}"}
                commanded = ("on", {"source": name})
        elif domain == "lock" and service == "unlock":          # real Home Assistant has it; GUPPI must never reach it (AC4)
            change = {"state": "unlocked"}
            commanded = ("unlocked", {})
        if change is None:
            return
        if device.obeys:
            self.at(self.clock() + timedelta(seconds=device.obey_delay_s), lambda: self._truth_changes(device, change))
        if entity.profile in ("opt", "ir") and entity.echo_delay_s is not None and commanded is not None:
            self.at(self.clock() + timedelta(seconds=entity.echo_delay_s), lambda: self._echo(entity, *commanded))

    # ----- reading the record
    def calls_for(self, domain: str | None = None) -> list[Call]:
        return [c for c in self.calls if domain is None or c.domain == domain]
