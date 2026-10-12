"""Interprets the withheld cases of O-10 (written by a separate author who never saw the implementation or its tests) against a simulated
household.  The runner knows the case format of the author's kit and nothing about any case: it was written and committed before the cases
existed, and it cannot change an expectation."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from guppi.everyday.contract import Capability, Channel, Refusal, TypedAction
from rig import ANN, NOBODY, VOICE, Rig
from sim_ha.world import iso

PRINCIPALS = {"strong": ANN, "voice": VOICE, "none": NOBODY}
RESOURCES = ("lamp", "tv", "lock")


def _truth(resource: str, value: Any, extra: dict) -> dict:
    if resource == "lamp":
        return {"on": value == "on" if isinstance(value, str) else bool(value)}
    if resource == "tv":
        return {"power": value, **{k: v for k, v in extra.items() if k == "input"}}
    return {"state": value}


def run_case(case: dict, tmp_path: Path) -> dict[str, Any]:
    spec = case.get("rig", {})
    rigs = {r: (spec.get(r, ["none", "none"])[0], spec.get(r, ["none", "none"])[1] == "probe") for r in RESOURCES}
    rig = Rig(tmp_path, **rigs)
    try:
        for name, cfg in case.get("device", {}).items():
            d = rig.device(name)
            d.obeys = cfg.get("obeys", True)
            d.obey_delay_s = cfg.get("obey_delay_s", 0)
        for name, cfg in case.get("hub", {}).items():
            if rigs[name][0] != "none":
                e = rig.entity(name)
                if "relay_delay_s" in cfg:
                    e.relay_delay_s = cfg["relay_delay_s"]
                if "echo_delay_s" in cfg:
                    e.echo_delay_s = cfg["echo_delay_s"]
        for b in case.get("baseline", []):
            extra = {k: v for k, v in b.items() if k not in ("resource", "value", "at")}
            value = b["value"]
            if b["resource"] == "lamp":
                rig.baseline("lamp", value == "on", at=b["at"])
            else:
                rig.baseline(b["resource"], value, at=b["at"], **extra)
        sim = rig.sim
        for ev in case.get("events", []):
            _schedule(rig, ev)
        rig.to(0)
        who = PRINCIPALS[case.get("principal", "strong")]
        token: str
        if case.get("read_lock"):
            token = rig.engine.read_lock(who, Channel.PRINCIPAL_DIRECT).token
        else:
            if case.get("fault_on_call"):
                fault = case["fault_on_call"]
                if fault.startswith("lost"):
                    sim.fail_next_call("lost", reaches_device=fault == "lost_reached")
                else:
                    sim.fail_next_call(fault)
            if case.get("say") is not None:
                out = rig.engine.say(who, Channel.PRINCIPAL_DIRECT, case["say"], "w")
                if hasattr(out, "request_id"):
                    out = rig.engine.authorize(out.request_id)
                    out = rig.engine.issue(out.request_id) if out.state.value == "authorized" else out
            else:
                cap, param = case["command"].rsplit(":", 1)
                out = rig.run(who, TypedAction(Capability(cap), param), "w")
            if isinstance(out, Refusal) or not hasattr(out, "request_id") or rig.engine.folded.requests[out.request_id].deadline_us is None:
                token = out.token
            else:
                token = rig.settle(out).token
        return {"id": case["id"], "token": token, "calls": len(sim.calls)}
    finally:
        rig.close()


def _schedule(rig: Rig, ev: dict) -> None:
    sim, res, at, kind = rig.sim, ev["resource"], ev["at"], ev["kind"]
    probe = f"probe-{res}"
    entity = lambda: rig.entity(res).entity_id      # noqa: E731
    offset = ev.get("event_time_offset_s")
    event_time = rig.t(at + offset) if offset is not None else None
    if kind == "probe_report":
        sim.probe_reports_truth(probe, rig.t(at), event_time=event_time)
    elif kind == "probe_says":
        fields = dict(ev["fields"])
        if ev.get("ts_offset_s") is not None:
            fields["ts"] = iso(rig.t(at + ev["ts_offset_s"]))
        sim.probe_says(probe, rig.t(at), **fields)
    elif kind == "hub_report":
        sim.hub_reports(entity(), rig.t(at), event_time=event_time)
    elif kind == "hub_says":
        sim.hub_says(entity(), rig.t(at), ev["state"], **ev.get("attributes", {}))
    elif kind == "hub_malformed":
        sim.hub_raw(entity(), rig.t(at), b"{broken")
    elif kind == "hub_not_found":
        sim.not_found(entity(), rig.t(at))
    elif kind == "hub_unavailable":
        sim.forge_hub(entity(), rig.t(at), "unavailable")
    elif kind == "device_changes":
        sim.device_changes(res, rig.t(at), **ev["fields"])
    elif kind == "rename_entity":
        sim.rename_entity(entity(), entity() + "_renamed", rig.t(at))
    else:
        raise ValueError(f"unknown event kind {kind!r}")


def run_file(path: Path) -> list[dict[str, Any]]:
    doc = json.loads(path.read_text())
    out = []
    for case in doc["cases"]:
        with tempfile.TemporaryDirectory() as tmp:
            got = run_case(case, Path(tmp))
        got["expected"] = case["expected"]
        got["expected_calls"] = case.get("expected_calls")
        got["ok"] = got["token"] == case["expected"] and (case.get("expected_calls") is None or got["calls"] == case["expected_calls"])
        out.append(got)
    return out
