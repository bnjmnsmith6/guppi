"""Stage 1 input: an offline, HA-style inventory export turned into identity records (proposal section 2; DI-0-SPEC 4.1).

DI-0 reads only fixture data handed to it.  There is no Home Assistant client here and no way to reach one.
"""
from __future__ import annotations

from typing import Any

_DEVICE_FIELDS = {"id", "config_entry", "domain", "identifiers", "connections", "manufacturer", "model", "model_id", "sw_version",
                  "hw_version", "serial_number", "name", "via_device_id"}


def _device_record(d: dict) -> dict:
    keys: dict[str, Any] = {}
    for ident in d.get("identifiers") or []:
        if isinstance(ident, (list, tuple)) and len(ident) == 2:
            domain, value = ident
            if domain == "cast":
                keys["cast_uuid"] = value
            keys["ha_identifier"] = f"{domain}:{value}"
    for conn in d.get("connections") or []:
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
    props = f.get("properties") or {}
    keys = {k: props[k] for k in ("mac", "model", "manufacturer", "name", "serial", "cast_uuid") if props.get(k) is not None}
    return {"record_id": f"flow:{f.get('flow_id')}", "channel": "ha_discovery", "config_entry": f"flow:{f.get('flow_id')}",
            "derived_from": None, "keys": keys, "sw_version": props.get("sw_version"),
            "attributes": {"domain": f.get("domain"), "source": f.get("source"), "paired": bool(f.get("paired"))}}


def _plain_record(prefix: str, channel: str, i: int, r: dict) -> dict:
    """Review fix R3: the record id is assigned here, never taken from the data, and a derivation is never taken from data a device
    supplies (an announcement claiming to derive from an owner label laundered the owner's independent root)."""
    keys = r.get("keys") if isinstance(r.get("keys"), dict) else {}
    return {"record_id": f"{prefix}:{i}", "channel": channel, "config_entry": None, "derived_from": None,
            "keys": dict(keys), "sw_version": r.get("sw_version"),
            "attributes": {k: v for k, v in r.items() if k not in ("record_id", "keys", "kind", "derived_from", "sw_version")}}


def load_ha_export(export: dict) -> list[dict]:
    records: list[dict] = []
    records += [_device_record(d) for d in export.get("devices") or [] if isinstance(d, dict)]
    records += [_flow_record(f) for f in export.get("discovered") or [] if isinstance(f, dict)]
    for i, a in enumerate(export.get("announcements") or []):
        if isinstance(a, dict) and a.get("channel") in ("mdns", "ssdp"):
            records.append(_plain_record(a["channel"], a["channel"], i, a))
    for i, o in enumerate(export.get("owner_records") or []):
        if isinstance(o, dict) and o.get("kind") in ("owner_label", "owner_observation", "purchase_record"):
            records.append(_plain_record("owner", o["kind"], i, o))
    for i, lease in enumerate(export.get("router_leases") or []):
        if isinstance(lease, dict):
            records.append(_plain_record("lease", "router_lease", i, {"keys": {k: lease[k] for k in ("mac", "hostname", "ip") if k in lease}}))
    return records


def load_states(export: dict) -> dict[str, dict]:
    """Entity states by entity id (used only by the media-state view; a state is never a power value)."""
    return {s["entity_id"]: dict(s) for s in export.get("states") or [] if isinstance(s, dict) and "entity_id" in s}
