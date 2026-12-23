"""Stage 1 input: an offline, HA-style inventory export turned into identity records (proposal section 2; DI-0-SPEC 4.1).

DI-0 reads only fixture data handed to it.  There is no Home Assistant client here and no way to reach one.
"""
from __future__ import annotations

from typing import Any

_DEVICE_FIELDS = {"id", "config_entry", "domain", "identifiers", "connections", "manufacturer", "model", "model_id", "sw_version",
                  "hw_version", "serial_number", "name", "via_device_id"}


def _list(x: Any) -> list:
    return x if isinstance(x, list) else []


def _is(value: Any, expected: str) -> bool:
    """Whether ``value`` is a string with exactly the characters of ``expected``.  Compared on the characters themselves, so a str
    subclass overriding ``__eq__``/``__ne__`` cannot pose as (or deny being) a domain, connection type, channel or owner kind."""
    return isinstance(value, str) and str.__eq__(value, expected)


def _is_one_of(value: Any, options) -> bool:
    return isinstance(value, str) and any(str.__eq__(value, o) for o in options)


def _plain(value: str) -> str:
    return str.__str__(value)                   # a plain copy: dict lookups on it never dispatch to a subclass's __eq__/__hash__


def _device_record(d: dict) -> dict:
    keys: dict[str, Any] = {}
    for ident in _list(d.get("identifiers")):
        if isinstance(ident, (list, tuple)) and len(ident) == 2:
            domain, value = ident
            if _is(domain, "cast"):
                keys["cast_uuid"] = value
            keys["ha_identifier"] = f"{domain}:{value}"
    for conn in _list(d.get("connections")):
        if isinstance(conn, (list, tuple)) and len(conn) == 2 and _is(conn[0], "mac"):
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


_SECTIONS = ("devices", "discovered", "announcements", "owner_records", "router_leases")
_KNOWN_KEYS = frozenset(_SECTIONS) | {"states", "entities", "export_version", "_note"}
_OWNER_KINDS = ("owner_label", "owner_observation", "purchase_record")
_LEASE_FIELDS = ("mac", "hostname", "ip")
# Final narrow review (R6): input that cannot be mapped is counted under one of these fixed codes.  No input text is ever echoed.
REJECTION_CODES = frozenset({"export:NOT_AN_OBJECT", "export:SECTION_IGNORED", "announcements:UNSUPPORTED_CHANNEL",
                             "owner_records:UNKNOWN_KIND", "owner_records:DERIVATION_UNRESOLVED", "router_leases:FIELD_IGNORED"}
                            | {f"{s}:{c}" for s in _SECTIONS for c in ("NOT_A_LIST", "ENTRY_NOT_AN_OBJECT")})


def load_ha_export(export: dict) -> list[dict]:
    return load_ha_export_with_report(export)[0]


def load_ha_export_with_report(export: Any) -> tuple[list[dict], dict[str, int]]:
    """Identity records, and a count per reason of the input that could not be mapped (final narrow review, R6)."""
    rejected: dict[str, int] = {}

    def reject(code: str, n: int = 1) -> None:
        rejected[code] = rejected.get(code, 0) + n

    if not isinstance(export, dict):
        reject("export:NOT_AN_OBJECT")
        return [], rejected
    reject("export:SECTION_IGNORED", sum(1 for k in export if k not in _KNOWN_KEYS))
    sections = {}
    for name in _SECTIONS:
        value = export.get(name)
        if value is not None and not isinstance(value, list):
            reject(f"{name}:NOT_A_LIST")
        entries = _list(value)
        reject(f"{name}:ENTRY_NOT_AN_OBJECT", sum(1 for e in entries if not isinstance(e, dict)))
        sections[name] = entries
    records: list[dict] = []
    records += [_device_record(d) for d in sections["devices"] if isinstance(d, dict)]
    records += [_flow_record(f) for f in sections["discovered"] if isinstance(f, dict)]
    for i, a in enumerate(sections["announcements"]):
        if isinstance(a, dict):
            if _is_one_of(a.get("channel"), ("mdns", "ssdp")):
                records.append(_plain_record(a["channel"], a["channel"], i, a))
            else:
                reject("announcements:UNSUPPORTED_CHANNEL")
    owner = sections["owner_records"]
    accepted = {f"owner:{i}": o for i, o in enumerate(owner) if isinstance(o, dict) and _is_one_of(o.get("kind"), _OWNER_KINDS)}
    reject("owner_records:UNKNOWN_KIND", sum(1 for o in owner if isinstance(o, dict) and not _is_one_of(o.get("kind"), _OWNER_KINDS)))

    def resolves(rid: str) -> bool:
        """re-review N3: the owner may declare that one of their records copies another of theirs (one act, one root).  R6: the
        chain must end at an accepted owner record with no declaration; a missing, rejected or cyclic target (itself included) does
        not resolve."""
        seen = set()
        while True:
            declared = accepted[rid].get("derived_from")
            if declared is None:
                return True
            if not isinstance(declared, str):
                return False
            declared = _plain(declared)
            if declared not in accepted or declared in seen or declared == rid:
                return False
            seen.add(rid)
            rid = declared

    for i, o in enumerate(owner):
        rid = f"owner:{i}"
        if rid not in accepted:
            continue
        declared = o.get("derived_from")
        src = _plain(declared) if declared is not None and resolves(rid) else None
        record = _plain_record("owner", o["kind"], i, o, derived_from=src)
        if declared is not None and src is None:
            # kept, never dropped and never independent: its root is its own and not independent (identity.root_of)
            record["derivation_unresolved"] = True
            reject("owner_records:DERIVATION_UNRESOLVED")
        records.append(record)
    for i, lease in enumerate(sections["router_leases"]):
        if isinstance(lease, dict):
            reject("router_leases:FIELD_IGNORED", sum(1 for k in lease if k not in _LEASE_FIELDS))
            records.append(_plain_record("lease", "router_lease", i, {"keys": {k: lease[k] for k in _LEASE_FIELDS if k in lease}}))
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
    return records, {k: v for k, v in rejected.items() if v}


def load_states(export: dict) -> dict[str, dict]:
    """Entity states by entity id (used only by the media-state view; a state is never a power value)."""
    if not isinstance(export, dict):
        return {}
    states = export.get("states") or []
    try:
        iter(states)
    except TypeError:                                  # a non-iterable "states" value holds no states
        return {}
    out: dict[str, dict] = {}
    for s in states:
        if isinstance(s, dict) and "entity_id" in s:
            try:
                hash(s["entity_id"])
            except TypeError:                          # an unhashable entity id cannot key the result: skipped
                continue
            out[s["entity_id"]] = dict(s)
    return out
