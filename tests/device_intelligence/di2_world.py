"""DI-2 (offline household awareness): a synthetic six-device household, built with the unchanged M1 harness.  Test code only.
Placeholders only: locally administered MACs (02:...), all-zero UUIDs, generic room labels."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import m1_world as w
from m1_scenes import routes
from guppi.awareness import replay as rp
from guppi.awareness.explain import Scene
from guppi.awareness.infer import Link

FIX = Path(__file__).parent / "fixtures" / "di2"
T0 = datetime(2026, 11, 1, 20, 0, 0, tzinfo=timezone.utc)
UUID_TV = "00000000-0000-4000-8000-0000000000aa"
UUID_SPK = "00000000-0000-4000-8000-0000000000dd"
DEVICES = {
    "dev_tv_a": {"id": "dev_tv_a", "config_entry": "ce_cast", "domain": "cast", "identifiers": [["cast", UUID_TV]],
                 "connections": [["mac", "02:00:00:00:00:0a"]], "manufacturer": "Vendor-A", "model": "TV-X", "name": "TV A"},
    "dev_plug_b": {"id": "dev_plug_b", "config_entry": "ce_plug", "domain": "plug_x", "identifiers": [["plug_x", "plug-b-0001"]],
                   "connections": [["mac", "02:00:00:00:00:0b"]], "manufacturer": "Vendor-B", "model": "PLUG-1", "name": "Plug B"},
    "dev_lamp_c": {"id": "dev_lamp_c", "config_entry": "ce_lamp", "domain": "lamp_x", "identifiers": [["lamp_x", "lamp-c-0001"]],
                   "manufacturer": "Vendor-C", "model": "LAMP-1", "name": "Lamp C"},
    "dev_spk_d": {"id": "dev_spk_d", "config_entry": "ce_cast", "domain": "cast", "identifiers": [["cast", UUID_SPK]],
                  "connections": [["mac", "02:00:00:00:00:0d"]], "manufacturer": "Vendor-D", "model": "SPK-1", "name": "Speaker D"},
    "dev_lamp_e": {"id": "dev_lamp_e", "config_entry": "ce_lamp", "domain": "lamp_x", "identifiers": [["lamp_x", "lamp-e-0001"]],
                   "manufacturer": "Vendor-C", "model": "LAMP-1", "name": "Lamp E"},
    "dev_switch_f": {"id": "dev_switch_f", "config_entry": "ce_switch", "domain": "switch_x", "identifiers": [["switch_x", "switch-f-0001"]],
                     "connections": [["mac", "02:00:00:00:00:0f"]], "manufacturer": "Vendor-F", "model": "SW-1", "name": "Switch F"},
}
ENTITY_DEVICE = {"media_player.tv_a": "dev_tv_a", "binary_sensor.tv_a_power": "dev_tv_a", "binary_sensor.plug_b_load": "dev_plug_b",
                 "sensor.plug_b_power": "dev_plug_b", "light.lamp_c": "dev_lamp_c", "media_player.spk_d": "dev_spk_d",
                 "light.lamp_e": "dev_lamp_e", "binary_sensor.switch_f_load": "dev_switch_f"}
FLOW_REMOTE = {"flow_id": "flow_r1", "domain": "remote_x", "source": "zeroconf", "paired": False,
               "properties": {"name": "TV A", "mac": "02:00:00:00:00:0a", "model": "TV-X", "manufacturer": "Vendor-A"}}
THRESHOLD_W = Fraction(10)


def manifest() -> dict:
    return json.loads((FIX / "governance.json").read_text())


def layout() -> dict:
    return dict(json.loads((FIX / "layout.json").read_text())["rooms"])


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def st(entity_id: str, state, when, *, assumed: bool = False, **attrs) -> dict:
    d = {"entity_id": entity_id, "attributes": {"assumed_state": assumed, **attrs}}
    if state is not None:
        d["state"] = state
    if when is not None:
        d["last_reported"] = when if isinstance(when, str) else when.isoformat()
    return d


def snap(states, *, sid: str = "s", captured: datetime | None = None, devices=None, entities=None, discovered=None, **extra) -> bytes:
    tree = {"format": "guppi.sim-ha-snapshot/1", "synthetic": True, "_note": "SYNTHETIC", "snapshot_id": sid, "exporter": "sim-a",
            "captured_at": (captured or T0).isoformat(),
            "devices": list(DEVICES.values()) if devices is None else devices,
            "discovered": [FLOW_REMOTE] if discovered is None else discovered,
            "entities": [{"entity_id": e, "device_id": d, "platform": "x"} for e, d in ENTITY_DEVICE.items()] if entities is None else entities,
            "states": list(states), "events": [], "owner_records": []}
    tree.update(extra)
    return json.dumps(tree).encode()


def links() -> tuple:
    return (Link("R-MEDIA-POWER", ("tv_a", "media_state"), ("tv_a", "power")),
            Link("R-DRAW", ("tv_a", "draw_w"), ("tv_a", "power"), threshold=THRESHOLD_W))


def scene(tmp_path, schedule, *, man: dict | None = None, link_set: tuple | None = None):
    """Build the simulated world from the DI-2 manifest, replay ``schedule`` [(receipt, payload)], and return an M1 Scene."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    m = man or manifest()
    world = w.build(tmp_path / "k.db", m)
    r = routes(world)
    steps = rp.replay(world.kernel, world.clock.at, schedule, r)
    names = {res["id"]: res["name"] for res in m["resources"]}
    specs = {(res["id"], p): spec for res in m["resources"] for p, spec in res["properties"].items()}
    return Scene(world.kernel, names, r, links() if link_set is None else link_set, tuple(steps), specs)


def fresh_all(t: datetime, *, media="playing", draw="80", load="on", tv_power=None, lamp_c="on", spk="idle", lamp_e="off",
              switch_f="off") -> list:
    """Every routed entity reporting at ``t`` (None leaves an entity out)."""
    out = []
    for eid, val in (("media_player.tv_a", media), ("sensor.plug_b_power", draw), ("binary_sensor.plug_b_load", load),
                     ("binary_sensor.tv_a_power", tv_power), ("light.lamp_c", lamp_c), ("media_player.spk_d", spk),
                     ("light.lamp_e", lamp_e), ("binary_sensor.switch_f_load", switch_f)):
        if val is not None:
            out.append(st(eid, val, t))
    return out


def manifest_with_assumed(source_id: str) -> dict:
    """The DI-2 manifest plus an ``#assumed`` route for one measured source (HH-21e; test-local, the shipped fixture is unchanged).
    Both routes are marked ``same_root``, as for Lamp C, so the manifest passes ``check_manifest``."""
    m = manifest()
    why = "one entity; measured and assumed reports go to separate sources and never both count"
    base = next(s for s in m["sources"] if s["source_id"] == source_id)
    base.update(same_root=True, same_root_why=why)
    extra = json.loads(json.dumps(base))
    extra.update(source_id=source_id + "#assumed", assumed=True)
    extra["target"] = dict(extra["target"], basis="estimated")
    m["sources"].append(extra)
    return m
