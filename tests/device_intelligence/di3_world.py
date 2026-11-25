"""DI-3 (offline observation tracking): small builders over the DI-2 synthetic household.  Test code only; placeholders only."""
from __future__ import annotations

import di2_world as h

LAMP_C = "light.lamp_c"
TV_MEDIA = "media_player.tv_a"
TV_POWER = "binary_sensor.tv_a_power"
PLUG_LOAD = "binary_sensor.plug_b_load"
PLUG_DRAW = "sensor.plug_b_power"
SRC = {LAMP_C: "sim.light.lamp_c", TV_MEDIA: "sim.media_player.tv_a", TV_POWER: "sim.binary_sensor.tv_a_power",
       PLUG_LOAD: "sim.binary_sensor.plug_b_load", PLUG_DRAW: "sim.sensor.plug_b_power"}


def cmd(target: str, at, domain: str = "x") -> dict:
    return {"type": "call_service", "domain": domain, "service": "SERVICE_A", "target": target,
            "at": at if isinstance(at, str) else at.isoformat()}


def snap(states, sid: str, *, events=(), **kw) -> bytes:
    return h.snap(states, sid=sid, events=list(events), **kw)


def bad() -> bytes:
    return b'{"format": "not-a-snapshot"}'
