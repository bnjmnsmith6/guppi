"""Stage 1 input: an offline, HA-style inventory export turned into identity records (proposal section 2; DI-0-SPEC 4.1).

DI-0 reads only fixture data handed to it.  There is no Home Assistant client here and no way to reach one.
"""
from __future__ import annotations

from typing import Any

_DEVICE_FIELDS = {"id", "config_entry", "domain", "identifiers", "connections", "manufacturer", "model", "model_id", "sw_version",
                  "hw_version", "serial_number", "name", "via_device_id"}


def _list(x: Any) -> list:
    return x if isinstance(x, list) else []


def _device_record(d: dict) -> dict:
    keys: dict[str, Any] = {}
    for ident in _list(d.get("identifiers")):
        if isinstance(ident, (list, tuple)) and len(ident) == 2:
            domain, value = ident
            if domain == "cast":
                keys["cast_uuid"] = value
            keys["ha_identifier"] = f"{domain}:{value}"
    for conn in _list(d.get("connections")):
        if isinstance(conn, (list, tuple)) and len(conn) == 2 and conn[0] == "mac":
            keys["mac"] = conn[1]
    for src, dst in (("manufacturer", "manufacturer"), ("model", "model"), ("serial_number", "serial"), ("name", "name")):
        if d.get(src) is not None:
            keys[dst] = d[src]
    unmapped = {k: v for k, v in d.items() if k not in _DEVICE_FIELDS}
    attributes = {"domain": d.get("domain"), "via_device_id": d.get("via_device_id"), "model_id": d.get("model_id")}
    if unmapped:
        attributes["unmapped"] = unmapped              # UK-3: recorded, never promoted to identity or capability
    return {"record_id": f"dev:{d.get('id')}", "channel": "ha_registry", "config_entry": d.get("config_entry"), "derived_from": None,
            "keys": keys, "sw_version": d.get("sw_version"), "hw_version": d.get("hw_version"), "attributes": attributes}


def _flow_record(f: dict) -> dict:
    props = f.get("properties") if isinstance(f.get("properties"), dict) else {}     # device-supplied: any shape
    keys = {k: props[k] for k in ("mac", "model", "manufacturer", "name", "serial", "cast_uuid") if props.get(k) is not None}
    return {"record_id": f"flow:{f.get('flow_id')}", "channel": "ha_discovery", "config_entry": f"flow:{f.get('flow_id')}",
            "derived_from": None, "keys": keys, "sw_version": props.get("sw_version"),
            "attributes": {"domain": f.get("domain"), "source": f.get("source"), "paired": bool(f.get("paired"))}}


def _plain_record(prefix: str, channel: str, i: int, r: dict, derived_from: str | None = None) -> dict:
    """Review fix R3: the record id is assigned here, never taken from the data, and a derivation is never taken from data a device
    supplies (an announcement claiming to derive from an owner label laundered the owner's independent root)."""
    keys = r.get("keys") if isinstance(r.get("keys"), dict) else {}
    return {"record_id": f"{prefix}:{i}", "channel": channel, "config_entry": None, "derived_from": derived_from,
            "keys": dict(keys), "sw_version": r.get("sw_version"),
            "attributes": {k: v for k, v in r.items() if k not in ("record_id", "keys", "kind", "derived_from", "sw_version")}}


def load_ha_export(export: dict) -> list[dict]:
    if not isinstance(export, dict):
        return []
    records: list[dict] = []
    records += [_device_record(d) for d in _list(export.get("devices")) if isinstance(d, dict)]
    records += [_flow_record(f) for f in _list(export.get("discovered")) if isinstance(f, dict)]
    for i, a in enumerate(_list(export.get("announcements"))):
        if isinstance(a, dict) and a.get("channel") in ("mdns", "ssdp"):
            records.append(_plain_record(a["channel"], a["channel"], i, a))
    owner = _list(export.get("owner_records"))
    owner_ids = {f"owner:{i}" for i in range(len(owner))}
    for i, o in enumerate(owner):
        if isinstance(o, dict) and o.get("kind") in ("owner_label", "owner_observation", "purchase_record"):
            # re-review N3: the owner may declare that one of their records copies another of theirs (one act, one root)
            src = o.get("derived_from") if o.get("derived_from") in owner_ids else None
            records.append(_plain_record("owner", o["kind"], i, o, derived_from=src))
    for i, lease in enumerate(_list(export.get("router_leases"))):
        if isinstance(lease, dict):
            records.append(_plain_record("lease", "router_lease", i, {"keys": {k: lease[k] for k in ("mac", "hostname", "ip") if k in lease}}))
    # re-review: a repeated export id must not make a real device vanish.  Review C6: a generated name may itself be an id in the
    # export ("x", "x", "x#2"), so every id as given is reserved first and a repeat gets the first free "#n"
    used = {str(r["record_id"]) for r in records}
    first: set[str] = set()
    next_n: dict[str, int] = {}
    for r in records:
        rid = str(r["record_id"])
        if rid not in first:
            first.add(rid)
            r["record_id"] = rid
            continue
        n = next_n.get(rid, 2)                            # second review R1: resume per id, so repeats cost linear time
        while f"{rid}#{n}" in used:
            n += 1
        r["record_id"] = f"{rid}#{n}"
        used.add(r["record_id"])
        next_n[rid] = n + 1
    return records


def load_states(export: dict) -> dict[str, dict]:
    """Entity states by entity id (used only by the media-state view; a state is never a power value)."""
    return {s["entity_id"]: dict(s) for s in export.get("states") or [] if isinstance(s, dict) and "entity_id" in s}
