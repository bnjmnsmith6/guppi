"""Device recognition (M1-AWARENESS-SPEC section 4; critique C4, D2).

Devices and discovered flows go through Device Intelligence's inventory loader and provenance-root reconciliation, unchanged: nothing
is merged, a shared name is never a key, and pair statuses are DI-0's.  Entities are attached to registry devices only by the
snapshot's own ``device_id`` field.  An entity whose device is unknown, contested or no longer the device first seen behind it is
**quarantined**: later layers must keep its reports out of known/observed answers (critique D2).  Roles come only from the mapping
target the (simulated) owner approved, never from anything a device says about itself.
"""
from __future__ import annotations

import enum
import json
from dataclasses import dataclass, field
from typing import Mapping

from guppi.device_intelligence import identity, inventory, textscan

from .snapshot import Snapshot

NOT_ENROLLED_NOTE = "simulated configuration; device not enrolled"
IDENTITY_KEYS = ("cast_uuid", "ha_identifier", "mac", "serial")
DISPLAY_MAX = 64
QUARANTINE_STATUSES = ("DEVICE_CONFLICT", "ORPHAN", "UNLISTED")
# A registry device whose strong identity is shared with another registry device (DI CONFLICT, SAME_ROOT_ONLY or CORROBORATED
# between two `dev:` records) cannot tell its entities' reports apart from the other's: both devices' entities are quarantined
# (W08 follow-up).  Name-only AMBIGUOUS links quarantine nothing.
SHARED_IDENTITY_LINKS = ("CONFLICT", "SAME_ROOT_ONLY", "CORROBORATED")


class Role(str, enum.Enum):
    MEDIA_SESSION = "media_session"      # what a media app session reports
    POWER_REPORTED = "power_reported"    # a source the simulated owner declared to report power
    POWER_DRAW = "power_draw"            # measured electrical draw
    UNCLASSIFIED = "unclassified"        # approved for a property this catalog does not know
    UNADMITTED = "unadmitted"            # no approved mapping: seen in a snapshot, not admitted as evidence


PROPERTY_ROLES = {"media_state": Role.MEDIA_SESSION, "power": Role.POWER_REPORTED, "draw_w": Role.POWER_DRAW}


def role_for(target: tuple | None) -> Role:
    if target is None:
        return Role.UNADMITTED
    return PROPERTY_ROLES.get(target[1], Role.UNCLASSIFIED)


@dataclass(frozen=True)
class DisplayText:
    quoted: str                # JSON-quoted, ASCII-only, capped: safe to place inside a sentence
    instruction_like: bool
    redacted: bool


def display(value) -> DisplayText | None:
    """Untrusted text for display only.  Never a key, never parsed for meaning."""
    if not isinstance(value, str):
        return None
    clean = textscan.redact_secrets(value)
    capped = clean if len(clean) <= DISPLAY_MAX else clean[:DISPLAY_MAX - 3] + "..."
    return DisplayText(json.dumps(capped, ensure_ascii=True), textscan.is_instruction_like(value), clean != value)


@dataclass(frozen=True)
class DeviceView:
    device_id: str
    record_id: str
    identity: dict                     # strong identifiers only (DI-0 sanitized); names are not identity
    name: DisplayText | None
    links: tuple                       # ((other record id, DI pair status), ...), sorted
    entities: tuple                    # entity ids attached by the snapshot's device_id
    flags: frozenset                   # DI reconciliation flags for this record
    note: str = NOT_ENROLLED_NOTE      # critique C4


@dataclass(frozen=True)
class EntityView:
    entity_id: str
    device_id: str | None
    status: str                        # ATTACHED | ORPHAN | DEVICE_CONFLICT | UNLISTED
    role: Role
    flags: frozenset                   # IDENTITY_CHANGED
    quarantined: bool
    quarantine_reasons: tuple
    baseline_identity: dict = field(default_factory=dict, compare=False)   # identity first seen behind this entity (sticky)


@dataclass(frozen=True)
class Recognition:
    snapshot_id: str
    devices: dict                      # device id -> DeviceView
    entities: dict                     # entity id -> EntityView
    pairs: dict                        # frozenset({record id, record id}) -> DI pair status
    refused: str | None                # DI reconciliation refusal, if any (nothing partial then)
    input_rejected: dict
    snapshot_counts: dict
    baselines: dict = field(default_factory=dict)   # entity id -> first-seen identity, kept while the entity is absent

    @property
    def quarantined(self) -> tuple:
        return tuple(eid for eid, e in self.entities.items() if e.quarantined)


def _changed(baseline: dict, current: dict) -> bool:
    """A key first seen that is now absent or different is a change; a key added later is enrichment."""
    return any(current.get(k) != v for k, v in baseline.items())


def recognize(snap: Snapshot, *, approved_targets: Mapping[str, tuple] | None = None, previous: Recognition | None = None,
              trust: identity.TrustPolicy | None = None) -> Recognition:
    targets = dict(approved_targets or {})
    for eid, t in targets.items():
        if not (isinstance(eid, str) and isinstance(t, tuple) and len(t) == 2 and all(isinstance(x, str) for x in t)):
            raise TypeError("approved_targets maps an entity id to a (resource, property) tuple")
    records, rejected = inventory.load_ha_export_with_report(snap.inventory_export())
    rec = identity.reconcile(records, (), trust)
    by_record = {r["record_id"]: r for r in rec.records}
    attached: dict[str, list[str]] = {}
    for row in snap.entities:
        if row.device_id is not None:
            attached.setdefault(row.device_id, []).append(row.entity_id)

    devices = {}
    for d in snap.devices:
        rid = f"dev:{d['id']}"
        keys = by_record.get(rid, {}).get("keys", {})
        links = sorted((next(iter(p - {rid})), s) for p, s in rec.pairs.items() if rid in p)
        devices[d["id"]] = DeviceView(d["id"], rid, {k: keys[k] for k in IDENTITY_KEYS if k in keys}, display(d.get("name")),
                                      tuple(links), tuple(attached.get(d["id"], ())), frozenset(rec.flags.get(rid, ())))

    rows = {row.entity_id: (row.device_id, row.status) for row in snap.entities}
    for s in snap.states:
        rows.setdefault(s["entity_id"], (None, "UNLISTED"))
    entities = {}
    for eid, (did, status) in rows.items():
        current = devices[did].identity if did is not None else {}
        baseline = dict(previous.baselines.get(eid, {})) if previous is not None else {}
        flags = set()
        if did is not None:
            if baseline and _changed(baseline, current):
                flags.add("IDENTITY_CHANGED")
            else:
                baseline.update({k: v for k, v in current.items() if k not in baseline})
        shared = did is not None and any(other.startswith("dev:") and link in SHARED_IDENTITY_LINKS for other, link in devices[did].links)
        bare = did is not None and not current                        # no strong identifier: a swap could never be seen
        reasons = tuple(r for r in (status if status in QUARANTINE_STATUSES else None, "NO_STRONG_IDENTITY" if bare else None,
                                    "IDENTITY_SHARED" if shared else None,
                                    "IDENTITY_CHANGED" if flags else None) if r)
        entities[eid] = EntityView(eid, did, status, role_for(targets.get(eid)), frozenset(flags), bool(reasons), reasons, baseline)

    baselines = dict(previous.baselines) if previous is not None else {}
    baselines.update({eid: e.baseline_identity for eid, e in entities.items()})
    return Recognition(snap.snapshot_id, devices, entities, dict(rec.pairs), rec.refused, dict(rejected), dict(snap.counts),
                       baselines)
