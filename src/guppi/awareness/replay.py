"""DI-1 / M1 (offline awareness): replay synthetic snapshots into the kernel (spec section 5; critique D2).

The ONLY kernel writer in ``guppi.awareness``.  It ingests through the kernel's public ``ingest`` and nothing else: it never
registers, proposes, approves or revokes.  The simulated receipt clock is set by the caller-supplied ``set_clock`` and never
moves backwards.  An entity recognition quarantined (DEVICE_CONFLICT, ORPHAN, UNLISTED, NO_STRONG_IDENTITY,
IDENTITY_SHARED, IDENTITY_CHANGED) is
skipped, so its reports never reach any projection.  So is an entity with no route, or whose route was declared for a different
device than recognition found (the manifest cannot split or swap devices unnoticed)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Mapping, Sequence

from guppi.sources._wire import to_jsonable

from .recognize import Recognition, recognize
from .snapshot import SnapshotRefused, decode

BACKWARDS = "replay:RECEIPT_BACKWARDS"


@dataclass(frozen=True)
class Route:
    source_id: str
    device_id: str                     # the registry device the (simulated) owner declared this source for: its provenance root
    target: tuple                      # (resource id, property)


@dataclass(frozen=True)
class Step:
    index: int
    received_at: datetime
    snapshot_id: str | None
    refused: str | None                # a fixed code; nothing from a refused step reached the kernel
    recognition: Recognition | None
    ingested: tuple                    # ((entity id, source id, raw seq), ...)
    skipped: tuple                     # ((entity id, reason), ...)
    last_seq: int
    reported: dict                     # entity id -> last_reported text (or None) for every surviving state
    dropped: frozenset                 # entity ids present but dropped by a snapshot rule
    flags: frozenset
    commands: tuple                    # display only, never evidence
    owner_records: tuple               # display only, never evidence


def _payload(state: dict) -> bytes:
    return json.dumps(to_jsonable(state), sort_keys=True, separators=(",", ":")).encode()


def replay(kernel, set_clock: Callable[[datetime], None], schedule: Sequence[tuple[datetime, bytes]],
           routes: Mapping[tuple[str, bool], Route], *, previous: Recognition | None = None) -> tuple[Step, ...]:
    steps, latest = [], None
    for index, (received_at, payload) in enumerate(schedule):
        if not isinstance(received_at, datetime) or received_at.utcoffset() is None:
            raise ValueError("every receipt time must be a timezone-aware datetime")

        def refused(code: str) -> Step:
            return Step(index, received_at, None, code, None, (), (), kernel.last_seq, {}, frozenset(), frozenset(), (), ())

        if latest is not None and received_at < latest:
            steps.append(refused(BACKWARDS))
            continue
        latest = received_at
        set_clock(received_at)
        try:
            snap = decode(payload, received_at=received_at)
        except SnapshotRefused as e:
            steps.append(refused(e.code))
            continue
        targets = {eid: r.target for (eid, _), r in routes.items()}
        rec = recognize(snap, approved_targets=targets, previous=previous)
        previous = rec
        ingested, skipped = [], []
        for state in sorted(snap.states, key=lambda s: s["entity_id"]):
            eid = state["entity_id"]
            view = rec.entities[eid]
            assumed = isinstance(state.get("attributes"), dict) and state["attributes"].get("assumed_state") is True
            route = routes.get((eid, assumed))
            if view.quarantined:
                skipped.append((eid, "QUARANTINED:" + "+".join(view.quarantine_reasons)))
            elif route is None:
                skipped.append((eid, "UNROUTED"))
            elif route.device_id != view.device_id:
                skipped.append((eid, "DEVICE_MISMATCH"))
            else:
                ingested.append((eid, route.source_id, kernel.ingest(route.source_id, _payload(state)).raw_seq))
        reported = {s["entity_id"]: s.get("last_reported") if isinstance(s.get("last_reported"), str) else None for s in snap.states}
        steps.append(Step(index, received_at, snap.snapshot_id, None, rec, tuple(ingested), tuple(skipped), kernel.last_seq, reported,
                          snap.dropped, snap.flags, snap.commands, snap.owner_records))
    return tuple(steps)


def verified_roots(steps: Sequence) -> dict:
    """source id -> the registry device recognition found for every entity ingested through it ('?' if that ever varied).
    The only root map the choke point (``timeline.observe``) trusts; the manifest's device ids are claims, this is evidence."""
    out: dict = {}
    for step in steps:
        for eid, sid, _ in step.ingested:
            dev = step.recognition.entities[eid].device_id
            out[sid] = dev if out.get(sid, dev) == dev else "?"
    return out

