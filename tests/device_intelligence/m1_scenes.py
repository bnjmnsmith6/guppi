"""DI-1 / M1 (offline awareness), PR 3: synthetic snapshots for the manifest's simulated household, and a harness around replay.
Test code only.  Placeholders only."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import m1_world as w
from guppi.awareness import replay as rp
from guppi.awareness import timeline as tl

UUID_TV = "00000000-0000-4000-8000-0000000000aa"
UUID_X = "00000000-0000-4000-8000-0000000000bb"
DEVICES = {
    "dev_tv_a": {"id": "dev_tv_a", "config_entry": "ce_cast", "domain": "cast", "identifiers": [["cast", UUID_TV]],
                 "connections": [["mac", "02:00:00:00:00:0a"]], "manufacturer": "Vendor-A", "model": "TV-X", "name": "TV A"},
    "dev_plug_b": {"id": "dev_plug_b", "config_entry": "ce_plug", "domain": "plug_x", "identifiers": [["plug_x", "plug-b-0001"]],
                   "connections": [["mac", "02:00:00:00:00:0b"]], "manufacturer": "Vendor-B", "model": "PLUG-1", "name": "Plug B"},
    "dev_lamp_c": {"id": "dev_lamp_c", "config_entry": "ce_lamp", "domain": "lamp_x", "identifiers": [["lamp_x", "lamp-c-0001"]],
                   "manufacturer": "Vendor-C", "model": "LAMP-1", "name": "Lamp C"},
}
ENTITY_DEVICE = {"media_player.tv_a": "dev_tv_a", "binary_sensor.tv_a_power": "dev_tv_a", "binary_sensor.plug_b_load": "dev_plug_b",
                 "sensor.plug_b_power": "dev_plug_b", "light.lamp_c": "dev_lamp_c"}


def iso(t: datetime) -> str:
    return t.isoformat()


def st(entity_id: str, state, at: datetime | str | None, *, assumed: bool = False, **attrs) -> dict:
    d = {"entity_id": entity_id, "attributes": {"assumed_state": assumed, **attrs}}
    if state is not None:
        d["state"] = state
    if at is not None:
        d["last_reported"] = at if isinstance(at, str) else iso(at)
    return d


def snap(states, *, sid: str = "s", captured: datetime = w.T0, devices=None, entities=None, **extra) -> bytes:
    tree = {"format": "guppi.sim-ha-snapshot/1", "synthetic": True, "_note": "SYNTHETIC", "snapshot_id": sid, "exporter": "sim-a",
            "captured_at": iso(captured), "devices": list(DEVICES.values()) if devices is None else devices, "discovered": [],
            "entities": [{"entity_id": e, "device_id": d, "platform": "x"} for e, d in ENTITY_DEVICE.items()] if entities is None else entities,
            "states": list(states), "events": [], "owner_records": []}
    tree.update(extra)
    return json.dumps(tree).encode()


def routes(world: w.World) -> dict:
    out = {}
    specs = {(r["id"], p) for r in world.manifest["resources"] for p in r["properties"]}
    for s in world.manifest["sources"]:
        key = (s["target"]["resource"], s["target"]["property"])
        assert key in specs
        out[(s["entity_id"], s["assumed"])] = rp.Route(s["source_id"], s["device_id"], key)
    return out


def run(tmp_path, schedule, manifest=None):
    """Build the world, replay ``schedule`` [(receipt, payload)], and return (world, steps, timeline)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    world = w.build(tmp_path / "k.db", manifest or w.load_manifest())
    r = routes(world)
    steps = rp.replay(world.kernel, world.clock.at, schedule, r)
    props = sorted({route.target for route in r.values()})
    roots = {route.source_id: route.device_id for route in r.values()}
    return world, steps, tl.timeline(world.kernel, steps, props, roots)


def after(t: datetime, seconds: float) -> datetime:
    return t + timedelta(seconds=seconds)
