"""State projection: a pure, replaceable answer derived from the ledger-derived observations.

``project(resource, property, now, upto_seq)`` answers: "as of knowledge horizon ``upto_seq``, what can we say
about instant ``now``?"  It stores nothing and chooses no winner between sources.  Rules, in order:

 1. Universe = observations derived at seq <= upto_seq.  Not the latest interpretation of their raw ->
    SUPERSEDED_INTERPRETATION; mapping not approved at upto_seq -> MAPPING_REVOKED; a claim its mapping was never
    authorised to make -> TARGET_NOT_AUTHORIZED (visible, but never influences status: an unauthorised write is not
    that source's report about the target); effective time > now -> OBSERVED_AFTER_NOW.  (Effective time = the
    instant the observation claims, unless the timestamp is itself the defect - missing, zone-less or ahead of
    receipt - in which case it is the receipt time.  An observation that is invalid for its *value* keeps its
    claimed time, so a bad early sample in a batch cannot outrank the valid samples taken after it.)
 2. Per source, its latest report over ALL its rows (valid or not).  Older rows -> SUPERSEDED.
 3. If a source's latest report is entirely invalid it contributes nothing (LATEST_INVALID): an older valid
    reading must not mask a source that is now emitting garbage.  Exact repeats collapse (DUPLICATE).
 4. A claim is fresh iff now - observed_at < ttl.  Expired claims -> TTL_EXPIRED.
 5. Fresh claims whose spread (max - min) exceeds the property tolerance (or, for booleans/enums, that are not all
    equal) -> DISPUTED.  Set-level on purpose: pairwise tolerance is not transitive.  No recency or trust winner.
 6. Otherwise KNOWN, or ESTIMATED iff every supporting claim's mapping declares basis=estimated.
 7. No fresh claims: expired claims -> STALE; else a source whose latest report is invalid -> INVALID; else UNKNOWN.
    A target that was never declared is UNKNOWN (UNDECLARED_TARGET).
 8. Payloads quarantined from a source that has had an approved mapping for this target are surfaced as a reason,
    so a firmware change reads as "stale because v2 payloads are quarantined", not as a silent gap.

Conservation: every observation considered lands in exactly one of supporting / conflicting / excluded.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from typing import Any

from .contract import (
    Basis, Quality, Reason, ResourceSpec, StateProjection, Status, ValueType, dec_value, from_us, mapping_from_dict,
    PropertySpec, resource_from_dict, to_us,
)


_TIME_DEFECTS = frozenset({Reason.MISSING_TIMESTAMP, Reason.TIMESTAMP_NAIVE, Reason.TIMESTAMP_AHEAD_OF_RECEIPT})


@dataclass(frozen=True)
class ObsRow:
    obs_id: int
    source_id: str
    value: Any
    quality: Quality
    observed_at_us: int | None
    received_at_us: int
    ttl_seconds: int
    basis: Basis
    latest_interpretation: bool
    mapping_status: str | None
    reasons: tuple[Reason, ...] = ()

    @property
    def effective_us(self) -> int:
        # Placed at the instant it claims, unless that claim is itself the defect; then the only trustworthy position is receipt.
        trusted = self.observed_at_us is not None and not _TIME_DEFECTS.intersection(self.reasons)
        return self.observed_at_us if trusted else self.received_at_us


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def compute_projection(resource_id: str, prop: str, spec: PropertySpec | None, rows: list[ObsRow], *,
                       now: datetime, upto_seq: int, quarantined_raw_seqs: tuple[int, ...]) -> StateProjection:
    now_us = to_us(now)
    excluded: dict[int, Reason] = {}
    reasons: list[Reason] = []

    def result(status: Status, **kw: Any) -> StateProjection:
        if quarantined_raw_seqs:
            reasons.append(Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE)
        supporting = tuple(sorted(kw.pop("supporting", ())))
        conflicting = tuple(sorted(kw.pop("conflicting", ())))
        out = StateProjection(
            resource_id=resource_id, property=prop, status=status, estimate=kw.pop("estimate", None),
            unit=None if spec is None else spec.canonical_unit, value_range=kw.pop("value_range", None),
            agreeing_sources=kw.pop("agreeing_sources", 0), supporting=supporting, conflicting=conflicting,
            excluded=tuple(sorted(excluded.items())), last_observed=kw.pop("last_observed", None),
            reasons=tuple(dict.fromkeys(reasons)), quarantined_raw_seqs=quarantined_raw_seqs, now=now, upto_seq=upto_seq,
        )
        if out.bucket_ids() != sorted(r.obs_id for r in rows):          # conservation: never silently drop evidence
            raise RuntimeError("projection lost or duplicated an observation")
        return out

    if spec is None:                                                     # rule 7: never declared
        for r in rows:
            excluded[r.obs_id] = Reason.UNDECLARED_TARGET
        reasons.append(Reason.UNDECLARED_TARGET)
        return result(Status.UNKNOWN)

    live: list[ObsRow] = []                                              # rule 1
    for r in rows:
        if not r.latest_interpretation:
            excluded[r.obs_id] = Reason.SUPERSEDED_INTERPRETATION
        elif r.mapping_status != "approved":
            excluded[r.obs_id] = Reason.MAPPING_REVOKED
        elif Reason.TARGET_NOT_AUTHORIZED in r.reasons:
            excluded[r.obs_id] = Reason.TARGET_NOT_AUTHORIZED
        elif r.effective_us > now_us:
            excluded[r.obs_id] = Reason.OBSERVED_AFTER_NOW
        else:
            live.append(r)

    by_source: dict[str, list[ObsRow]] = defaultdict(list)
    for r in live:
        by_source[r.source_id].append(r)

    claims: list[ObsRow] = []
    invalid_sources: list[str] = []
    for sid in sorted(by_source):
        group = sorted(by_source[sid], key=lambda r: (r.effective_us, r.obs_id))
        latest_us = group[-1].effective_us
        latest = [r for r in group if r.effective_us == latest_us]       # rule 2
        for r in group:
            if r.effective_us != latest_us:
                excluded[r.obs_id] = Reason.SUPERSEDED
        valid_latest = [r for r in latest if r.quality is Quality.VALID]
        if not valid_latest:                                             # rule 3
            for r in latest:
                excluded[r.obs_id] = Reason.LATEST_INVALID
            invalid_sources.append(sid)
            continue
        for r in latest:
            if r.quality is not Quality.VALID:
                excluded[r.obs_id] = Reason.INVALID
        kept: list[ObsRow] = []
        for r in valid_latest:
            if any(_same(r.value, k.value) for k in kept):
                excluded[r.obs_id] = Reason.DUPLICATE
            else:
                kept.append(r)
        claims.extend(kept)

    fresh: list[ObsRow] = []                                             # rule 4
    expired: list[ObsRow] = []
    for r in claims:
        (fresh if now_us - r.observed_at_us < r.ttl_seconds * 1_000_000 else expired).append(r)
    for r in expired:
        excluded[r.obs_id] = Reason.TTL_EXPIRED
    if invalid_sources:
        reasons.append(Reason.LATEST_INVALID)

    def preferred(rs: list[ObsRow]) -> ObsRow:                           # presentational tie-break, never a trust ranking
        return min(rs, key=lambda r: (-r.observed_at_us, r.source_id, r.obs_id))

    if fresh:                                                            # rules 5 and 6
        if spec.value_type is ValueType.NUMBER:
            lo, hi = min(r.value for r in fresh), max(r.value for r in fresh)
            disputed, value_range = (hi - lo) > spec.tolerance, (lo, hi)
        else:
            disputed, value_range = len({r.value for r in fresh}) > 1, None
        if disputed:
            return result(Status.DISPUTED, conflicting=[r.obs_id for r in fresh], value_range=value_range)
        status = Status.ESTIMATED if all(r.basis is Basis.ESTIMATED for r in fresh) else Status.KNOWN
        return result(status, supporting=[r.obs_id for r in fresh], estimate=preferred(fresh).value, value_range=value_range,
                      agreeing_sources=len({r.source_id for r in fresh}))
    if expired:                                                          # rule 7
        last = preferred(expired)
        age = Fraction(now_us - last.observed_at_us, 1_000_000)
        return result(Status.STALE, last_observed=(last.value, from_us(last.observed_at_us), age))
    if invalid_sources:
        return result(Status.INVALID)
    return result(Status.UNKNOWN)


# --------------------------------------------------------------------------- loading from the database

_ROWS_SQL = """
SELECT o.obs_id, o.source_id, o.value, o.quality, o.observed_at_us, o.received_at_us, o.ttl_seconds, o.basis,
       o.interp_id = (SELECT MAX(i.interp_id) FROM interpretation i WHERE i.raw_seq = o.raw_seq AND i.at_seq <= :upto),
       (SELECT ms.status FROM mapping_status ms WHERE ms.mapping_id = o.mapping_id AND ms.at_seq <= :upto ORDER BY ms.at_seq DESC LIMIT 1),
       o.reasons
FROM observation o
WHERE o.resource_id = :r AND o.property = :p AND o.at_seq <= :upto
ORDER BY o.obs_id
"""


def load_rows(conn: sqlite3.Connection, resource_id: str, prop: str, upto_seq: int) -> list[ObsRow]:
    out = []
    for (obs_id, sid, value, quality, obs_us, rec_us, ttl, basis, latest, status, reasons) in conn.execute(
            _ROWS_SQL, {"r": resource_id, "p": prop, "upto": upto_seq}):
        out.append(ObsRow(obs_id, sid, dec_value(value), Quality(quality), obs_us, rec_us, ttl, Basis(basis), bool(latest), status,
                          tuple(Reason(x) for x in json.loads(reasons))))
    return out


def load_property(conn: sqlite3.Connection, resource_id: str, prop: str, upto_seq: int) -> PropertySpec | None:
    row = conn.execute("SELECT spec FROM resource WHERE resource_id = ? AND at_seq <= ?", (resource_id, upto_seq)).fetchone()
    return resource_from_dict(json.loads(row[0])).properties.get(prop) if row else None


def load_resources(conn: sqlite3.Connection, upto_seq: int) -> dict[str, ResourceSpec]:
    return {rid: resource_from_dict(json.loads(spec))
            for rid, spec in conn.execute("SELECT resource_id, spec FROM resource WHERE at_seq <= ? ORDER BY resource_id", (upto_seq,))}


_QUARANTINED_SQL = """
SELECT i.raw_seq FROM interpretation i
WHERE i.at_seq <= :upto AND i.disposition = 'quarantined'
  AND i.interp_id = (SELECT MAX(i2.interp_id) FROM interpretation i2 WHERE i2.raw_seq = i.raw_seq AND i2.at_seq <= :upto)
  AND EXISTS (SELECT 1 FROM ledger l WHERE l.seq = i.raw_seq AND l.source_id = :sid)
  AND i.raw_seq > COALESCE((SELECT MAX(o.raw_seq) FROM observation o
                            WHERE o.source_id = :sid AND o.resource_id = :r AND o.property = :p AND o.at_seq <= :upto), 0)
ORDER BY i.raw_seq
"""


def quarantined_from_mapped_sources(conn: sqlite3.Connection, resource_id: str, prop: str, upto_seq: int) -> tuple[int, ...]:
    """Quarantined raws from sources that have an approved mapping for this target and no observation since."""
    mapped: set[str] = set()
    for mapping_id, spec in conn.execute("SELECT mapping_id, spec FROM mapping WHERE mapping_id <= ?", (upto_seq,)):
        m = mapping_from_dict(json.loads(spec))
        if (resource_id, prop) not in m.targets:
            continue
        ever_approved = conn.execute("SELECT 1 FROM mapping_status WHERE mapping_id = ? AND at_seq <= ? AND status = 'approved'",
                                     (mapping_id, upto_seq)).fetchone()
        if ever_approved:
            mapped.add(m.source_id)
    seqs: list[int] = []
    for sid in sorted(mapped):
        seqs.extend(r[0] for r in conn.execute(_QUARANTINED_SQL, {"upto": upto_seq, "sid": sid, "r": resource_id, "p": prop}))
    return tuple(sorted(seqs))


def project(conn: sqlite3.Connection, resource_id: str, prop: str, *, now: datetime, upto_seq: int) -> StateProjection:
    spec = load_property(conn, resource_id, prop, upto_seq)
    rows = load_rows(conn, resource_id, prop, upto_seq)
    quarantined = quarantined_from_mapped_sources(conn, resource_id, prop, upto_seq) if spec is not None else ()
    return compute_projection(resource_id, prop, spec, rows, now=now, upto_seq=upto_seq, quarantined_raw_seqs=quarantined)
