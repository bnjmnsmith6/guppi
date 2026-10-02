"""State projection: a pure, replaceable answer derived from the ledger-derived observations.

``project(resource, property, now, upto_seq)`` answers: "as of knowledge horizon ``upto_seq``, what can we say
about instant ``now``?"  It stores nothing and chooses no winner between sources.

Time.  Every observation has an event-time interval [earliest, latest]: a single instant when the source's own clock
stated one; an interval derived from GUPPI's receipt clock when the source could only say "this long before receipt"
(earliest unknown unless the mapping bounds the source's delivery delay); and the receipt instant when the claimed
time is itself the defect (missing, zone-less, ahead of receipt).  The projection never narrows an interval into an
instant and never invents an order the evidence does not establish.

Rules, in order:
 1. Universe = observations derived at seq <= upto_seq.  Not the latest interpretation of their raw ->
    SUPERSEDED_INTERPRETATION; mapping not approved at upto_seq -> MAPPING_REVOKED; a claim its mapping was never
    authorised to make -> TARGET_NOT_AUTHORIZED (visible, never influences status); earliest possible event time
    after ``now`` -> OBSERVED_AFTER_NOW.  A report that may or may not have happened by ``now`` (its interval straddles
    it) is kept, but only as possibly-current evidence: it can contradict (rules 2 and 5), never support or supersede.
 2. Per source, the reports that could be its newest: those not established to be older than another of its reports.
    The rest -> SUPERSEDED.  A report is established newer than another when its earliest possible time is after the
    other's latest, or when both came in one payload with receipt-relative times (the source's own offsets order them).
    If several could be newest and they disagree (or one of them is invalid), the order is uncertain (ORDER_UNCERTAIN).
 3. If none of a source's possibly-newest reports is valid it contributes nothing (LATEST_INVALID): an older valid
    reading must not mask a source now emitting garbage.  Exact repeats (same value, time, TTL, basis and marks) collapse
    (DUPLICATE).  For a boolean or enum target, a possibly-newest report whose value has no meaning (a code the table does
    not define, a label the property does not define, a value of the wrong type or unit) that is still within its TTL could be
    the contradiction nobody can read: the answer is marked VALUE_NOT_VALIDATED, whatever other sources say.
 4. Freshness is judged on the whole interval: fresh only if even the earliest possible time is within the TTL;
    expired if even the latest possible time is not (TTL_EXPIRED); otherwise FRESHNESS_UNCERTAIN.
 5. Fresh claims - together with any freshness-uncertain claims, which may be current too - whose spread (max - min)
    exceeds the property tolerance (or, for booleans/enums, that are not all equal) -> DISPUTED.  Set-level on purpose:
    pairwise tolerance is not transitive.  No recency or trust winner.  A freshness-uncertain claim can contradict an
    answer but never support one.
 6. Otherwise KNOWN, or ESTIMATED iff every supporting claim's mapping declares basis=estimated.
 7. No fresh claims: expired or freshness-uncertain claims -> STALE (FRESHNESS_UNCERTAIN noted when it applies);
    else a source whose newest report is invalid -> INVALID; else UNKNOWN.  An undeclared target is UNKNOWN.
 8. Payloads from a source with a mapping approved for this target (as of upto_seq) that cannot be read - quarantined,
    never interpreted (a derivation that did not commit), read only under a mapping no longer approved - are surfaced
    (QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE, with their raw seqs) and block action while they could still change the
    answer at ``now``: until verified evidence proves them superseded, or their receipt time proves them expired
    (``unreadable_evidence``).  So a firmware change reads as "stale because v2 payloads are quarantined", and a crash as
    "newer evidence not interpreted", not as a silent gap.
 9. ``uncertainties`` names what the answer rests on that is not fully established.  ``actionable`` is True only for
    a KNOWN answer free of uncertainty that blocks action.  A bounded event time alone does not block action once
    freshness is certain; uncertain order or freshness does, and so do MEANING_UNCORROBORATED (a supporting claim's
    mapping says its physical meaning is not independently checked) and VALUE_NOT_VALIDATED (a supporting boolean or enum
    value no passing conformance case validated), unless another agreeing source with neither mark supports the same
    answer: two marked sources never vouch for each other, and no source vouches for itself.  The value is still reported;
    it just authorises nothing.
    DERIVATION_UNVERIFIED blocks action too: an observation (or a quarantine) the answer could reflect was restored from a
    ledger record that this process has not yet re-derived from the raw evidence (e.g. its adapter is not installed), or
    the answer - including its uncertainties and whether it is actionable - would differ without such observations.

Conservation: every observation considered lands in exactly one of supporting / conflicting / excluded.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction
from typing import Any, Iterable

from .contract import (
    Basis, Quality, Reason, ResourceSpec, StateProjection, Status, ValueType, dec_value, from_us, mapping_from_dict,
    PropertySpec, resource_from_dict, to_us,
)


_TIME_DEFECTS = frozenset({Reason.MISSING_TIMESTAMP, Reason.TIMESTAMP_NAIVE, Reason.TIMESTAMP_AHEAD_OF_RECEIPT})
_MEANING_DEFECTS = frozenset({Reason.CODE_NOT_IN_TABLE, Reason.ENUM_NOT_ALLOWED, Reason.VALUE_TYPE_MISMATCH,   # a value nobody gave a meaning
                              Reason.UNIT_NOT_ACCEPTED})
_BLOCKS_ACTION = frozenset({Reason.ORDER_UNCERTAIN, Reason.FRESHNESS_UNCERTAIN, Reason.MEANING_UNCORROBORATED, Reason.DERIVATION_UNVERIFIED,
                            Reason.VALUE_NOT_VALIDATED, Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE})


@dataclass(frozen=True)
class ObsRow:
    obs_id: int
    source_id: str
    value: Any
    quality: Quality
    earliest_us: int | None
    latest_us: int | None
    received_at_us: int
    ttl_seconds: int
    basis: Basis
    latest_interpretation: bool
    mapping_status: str | None
    reasons: tuple[Reason, ...] = ()
    raw_seq: int = 0
    uncertainties: tuple[Reason, ...] = ()
    may_postdate_now: bool = False          # set by the projection: the interval straddles ``now``; latest_us is clipped to it
    verified: bool = True                   # False: restored from a ledger record this process has not re-derived
    skew_us: int = 0                        # the future-skew allowance it was derived under

    @property
    def time_defective(self) -> bool:
        return self.latest_us is None or bool(_TIME_DEFECTS.intersection(self.reasons))

    @property
    def lo(self) -> int | None:
        """Earliest possible event time (None: unbounded).  A defective claimed time is replaced by the receipt instant."""
        return self.received_at_us if self.time_defective else self.earliest_us

    @property
    def hi(self) -> int:
        """Latest possible event time."""
        return self.received_at_us if self.time_defective else self.latest_us

    @property
    def bounded(self) -> bool:
        return self.lo != self.hi


def _newer(a: ObsRow, b: ObsRow) -> bool:
    """Is ``a`` established to be newer than ``b``?  (Implies a.hi > b.hi, so the relation has no cycles.)"""
    if a.may_postdate_now:
        return False                        # it may not exist yet at ``now``, so it cannot displace anything
    if a.raw_seq == b.raw_seq and a.bounded and b.bounded:
        return a.hi > b.hi                  # one payload, one unknown anchor: the source's own relative offsets order them
    return a.lo is not None and a.lo > b.hi


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def _disagree(values: list[Any], spec: PropertySpec) -> bool:
    if spec.value_type is ValueType.NUMBER:
        return max(values) - min(values) > spec.tolerance
    return len(set(values)) > 1


def compute_projection(resource_id: str, prop: str, spec: PropertySpec | None, rows: list[ObsRow], *,
                       now: datetime, upto_seq: int, quarantined_raw_seqs: tuple[int, ...],
                       derivation_unverified: bool = False, uninterpreted_relevant: bool = False) -> StateProjection:
    now_us = to_us(now)
    excluded: dict[int, Reason] = {}
    reasons: list[Reason] = []
    uncertain: set[Reason] = {Reason.DERIVATION_UNVERIFIED} if derivation_unverified else set()
    undecodable = False                                                  # set by rule 3: some source's newest word has no meaning
    if uninterpreted_relevant:
        uncertain.add(Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE)     # newer evidence that could change the answer is unreadable
    order_uncertain_sources: set[str] = set()

    def result(status: Status, basis_rows: Iterable[ObsRow] = (), **kw: Any) -> StateProjection:
        basis_rows = list(basis_rows)
        if quarantined_raw_seqs:
            reasons.append(Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE)
        for r in basis_rows:
            uncertain.update(r.uncertainties)
            if r.source_id in order_uncertain_sources:
                uncertain.add(Reason.ORDER_UNCERTAIN)
        if status in (Status.KNOWN, Status.ESTIMATED):                   # an agreeing source whose meaning and value are not in question corroborates
            marks = {Reason.MEANING_UNCORROBORATED, Reason.VALUE_NOT_VALIDATED}
            questioned = {r.source_id for r in basis_rows if marks.intersection(r.uncertainties)}
            if any(r.source_id not in questioned for r in basis_rows):    # one clean source; two marked ones never vouch for each other
                uncertain.difference_update(marks)
        if undecodable:
            uncertain.add(Reason.VALUE_NOT_VALIDATED)                    # a source's newest word is a value nobody has given a meaning
        uncertainties = tuple(u for u in Reason if u in uncertain)           # stable order
        window = None
        if basis_rows:
            los = [r.lo for r in basis_rows]
            window = (None if None in los else from_us(min(los)), from_us(max(r.hi for r in basis_rows)))
        out = StateProjection(
            resource_id=resource_id, property=prop, status=status, estimate=kw.pop("estimate", None),
            unit=None if spec is None else spec.canonical_unit, value_range=kw.pop("value_range", None),
            agreeing_sources=kw.pop("agreeing_sources", 0), supporting=tuple(sorted(kw.pop("supporting", ()))),
            conflicting=tuple(sorted(kw.pop("conflicting", ()))), excluded=tuple(sorted(excluded.items())),
            last_observed=kw.pop("last_observed", None), reasons=tuple(dict.fromkeys(reasons)),
            quarantined_raw_seqs=quarantined_raw_seqs, now=now, upto_seq=upto_seq, uncertainties=uncertainties,
            observed_window=window, actionable=status is Status.KNOWN and not _BLOCKS_ACTION.intersection(uncertainties),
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
        elif r.lo is not None and r.lo > now_us:
            excluded[r.obs_id] = Reason.OBSERVED_AFTER_NOW
        elif r.hi > now_us:
            live.append(replace(r, latest_us=now_us, may_postdate_now=True))
        else:
            live.append(r)

    by_source: dict[str, list[ObsRow]] = defaultdict(list)
    for r in live:
        by_source[r.source_id].append(r)

    claims: list[ObsRow] = []
    invalid_sources: list[str] = []
    for sid in sorted(by_source):                                        # rules 2 and 3
        group = sorted(by_source[sid], key=lambda r: r.obs_id)
        floor = max((r.lo for r in group if r.lo is not None and not r.may_postdate_now), default=None)
        candidates = [r for r in group if floor is None or r.hi >= floor]
        newest = [r for r in candidates if not any(_newer(o, r) for o in candidates)]
        newest_ids = {r.obs_id for r in newest}
        for r in group:
            if r.obs_id not in newest_ids:
                excluded[r.obs_id] = Reason.SUPERSEDED
        valid_newest = [r for r in newest if r.quality is Quality.VALID]
        undecodable = undecodable or spec.value_type is not ValueType.NUMBER and any(
            _MEANING_DEFECTS.intersection(r.reasons) and now_us - r.hi < r.ttl_seconds * 1_000_000 for r in newest)
        if not valid_newest:
            for r in newest:
                excluded[r.obs_id] = Reason.LATEST_INVALID
            invalid_sources.append(sid)
            continue
        kept: list[ObsRow] = []
        for r in newest:
            if r.quality is not Quality.VALID:
                excluded[r.obs_id] = Reason.INVALID
            elif any(_same(r.value, k.value) and (r.lo, r.hi, r.ttl_seconds, r.basis) == (k.lo, k.hi, k.ttl_seconds, k.basis)
                     and set(r.uncertainties) == set(k.uncertainties) for k in kept):
                excluded[r.obs_id] = Reason.DUPLICATE
            else:
                kept.append(r)
        positions = {(r.lo, r.hi) for r in newest}
        if len(newest) > 1 and (len(positions) > 1 or any(r.bounded or r.may_postdate_now for r in newest)):     # not one shared instant
            if len(valid_newest) < len(newest) or _disagree([r.value for r in kept], spec):
                order_uncertain_sources.add(sid)
        claims.extend(kept)

    fresh: list[ObsRow] = []                                             # rule 4
    expired: list[ObsRow] = []
    unsure: list[ObsRow] = []
    for r in claims:
        ttl_us = r.ttl_seconds * 1_000_000
        if r.lo is not None and now_us - r.lo < ttl_us and not r.may_postdate_now:
            fresh.append(r)
        elif now_us - r.hi >= ttl_us:
            expired.append(r)
            excluded[r.obs_id] = Reason.TTL_EXPIRED
        else:
            unsure.append(r)
            excluded[r.obs_id] = Reason.FRESHNESS_UNCERTAIN
    if invalid_sources:
        reasons.append(Reason.LATEST_INVALID)

    def preferred(rs: list[ObsRow]) -> ObsRow:                           # presentational tie-break, never a trust ranking
        return min(rs, key=lambda r: (-r.hi, r.source_id, r.obs_id))

    if fresh:                                                            # rules 5 and 6
        contenders = fresh + unsure                                      # a possibly-current claim can still contradict
        values = [r.value for r in contenders]
        if _disagree(values, spec):
            for r in unsure:
                del excluded[r.obs_id]                                   # conflicting, not excluded
                uncertain.add(Reason.FRESHNESS_UNCERTAIN)
            value_range = (min(values), max(values)) if spec.value_type is ValueType.NUMBER else None
            return result(Status.DISPUTED, contenders, conflicting=[r.obs_id for r in contenders], value_range=value_range)
        values = [r.value for r in fresh]
        value_range = (min(values), max(values)) if spec.value_type is ValueType.NUMBER else None
        status = Status.ESTIMATED if all(r.basis is Basis.ESTIMATED for r in fresh) else Status.KNOWN
        return result(status, fresh, supporting=[r.obs_id for r in fresh], estimate=preferred(fresh).value,
                      value_range=value_range, agreeing_sources=len({r.source_id for r in fresh}))
    if expired or unsure:                                                # rule 7
        last = preferred(expired + unsure)
        if unsure:
            uncertain.add(Reason.FRESHNESS_UNCERTAIN)
        return result(Status.STALE, [last], last_observed=(last.value, from_us(last.hi), Fraction(now_us - last.hi, 1_000_000)))
    if invalid_sources:
        return result(Status.INVALID)
    return result(Status.UNKNOWN)


# --------------------------------------------------------------------------- loading from the database

_ROWS_SQL = """
SELECT o.obs_id, o.source_id, o.value, o.quality, o.observed_earliest_us, o.observed_latest_us, o.received_at_us, o.ttl_seconds, o.basis,
       o.interp_id = (SELECT MAX(i.interp_id) FROM interpretation i WHERE i.raw_seq = o.raw_seq AND i.at_seq <= :upto),
       (SELECT ms.status FROM mapping_status ms WHERE ms.mapping_id = o.mapping_id AND ms.at_seq <= :upto ORDER BY ms.at_seq DESC LIMIT 1),
       o.reasons, o.raw_seq, o.uncertainties, i.verified, i.skew_us
FROM observation o JOIN interpretation i ON i.interp_id = o.interp_id
WHERE o.resource_id = :r AND o.property = :p AND o.at_seq <= :upto
ORDER BY o.obs_id
"""


def load_rows(conn: sqlite3.Connection, resource_id: str, prop: str, upto_seq: int) -> list[ObsRow]:
    out = []
    for (obs_id, sid, value, quality, earliest, latest, rec_us, ttl, basis, latest_interp, status, reasons, raw_seq, uncertainties,
         verified, skew_us) in conn.execute(
            _ROWS_SQL, {"r": resource_id, "p": prop, "upto": upto_seq}):
        out.append(ObsRow(obs_id=obs_id, source_id=sid, value=dec_value(value), quality=Quality(quality), earliest_us=earliest,
                          latest_us=latest, received_at_us=rec_us, ttl_seconds=ttl, basis=Basis(basis),
                          latest_interpretation=bool(latest_interp), mapping_status=status,
                          reasons=tuple(Reason(x) for x in json.loads(reasons)), raw_seq=raw_seq,
                          uncertainties=tuple(Reason(x) for x in json.loads(uncertainties)), verified=bool(verified), skew_us=skew_us))
    return out


def load_property(conn: sqlite3.Connection, resource_id: str, prop: str, upto_seq: int) -> PropertySpec | None:
    row = conn.execute("SELECT spec FROM resource WHERE resource_id = ? AND at_seq <= ?", (resource_id, upto_seq)).fetchone()
    return resource_from_dict(json.loads(row[0])).properties.get(prop) if row else None


def load_resources(conn: sqlite3.Connection, upto_seq: int) -> dict[str, ResourceSpec]:
    return {rid: resource_from_dict(json.loads(spec))
            for rid, spec in conn.execute("SELECT resource_id, spec FROM resource WHERE at_seq <= ? ORDER BY resource_id", (upto_seq,))}


_LATEST_STATUS = "(SELECT ms.status FROM mapping_status ms WHERE ms.mapping_id = i.mapping_id AND ms.at_seq <= :upto ORDER BY ms.at_seq DESC LIMIT 1)"
_UNREADABLE_SQL = f"""
SELECT l.seq, l.at_us, i.interp_id IS NULL OR i.disposition = 'quarantined' OR {_LATEST_STATUS} IS NOT 'approved',
       COALESCE(i.verified, 1) = 0,
       MAX(:skew, COALESCE((SELECT MAX(i3.skew_us) FROM interpretation i3 WHERE i3.raw_seq = l.seq AND i3.at_seq <= :upto), 0))
FROM ledger l
LEFT JOIN interpretation i ON i.interp_id = (SELECT MAX(i2.interp_id) FROM interpretation i2 WHERE i2.raw_seq = l.seq AND i2.at_seq <= :upto)
WHERE l.kind = 'raw' AND l.source_id = :sid AND l.seq <= :upto
  AND (i.interp_id IS NULL OR i.disposition = 'quarantined' OR i.verified = 0 OR {_LATEST_STATUS} IS NOT 'approved')
ORDER BY l.seq
"""


def newest_verified(rows: list[ObsRow], now_us: int) -> dict[str, int]:
    """Per source, the latest earliest-possible time of its verified evidence for this target that is live in the projection
    (latest interpretation, mapping approved, authorised) and has already happened at ``now``."""
    newest: dict[str, int] = {}
    for r in rows:
        if r.verified and r.latest_interpretation and r.mapping_status == "approved" and Reason.TARGET_NOT_AUTHORIZED not in r.reasons \
                and r.lo is not None and r.hi <= now_us:
            newest[r.source_id] = max(newest.get(r.source_id, r.lo), r.lo)
    return newest


def could_still_matter(received_us: int, skew_us: int, newest_verified_us: int | None, now_us: int, max_ttl_us: int) -> bool:
    """Could a payload received at ``received_us``, whose claims cannot be timed later than ``received_us + skew_us``, still
    change the answer at ``now``?  Not if its source's verified evidence is established newer, nor if it has expired."""
    bound = received_us + skew_us
    return not (newest_verified_us is not None and newest_verified_us > bound) and now_us - bound < max_ttl_us


def unreadable_evidence(conn: sqlite3.Connection, spec: PropertySpec, resource_id: str, prop: str, rows: list[ObsRow], *,
                        now: datetime, upto_seq: int, max_future_skew_us: int) -> tuple[tuple[int, ...], bool]:
    """Payloads whose evidence about this target this process cannot read or vouch for, and that could still change the answer
    at ``now``: (uninterpreted raw seqs, whether any such payload's derivation is unverified).

    Which payloads.  Those from a source that, as of ``upto_seq``, has an approved mapping for this target, whose latest
    interpretation is missing (the derivation never committed), quarantined (including received outside every validity period:
    no approved meaning yet, pending the operator), under a mapping no longer approved, or restored from the ledger but not
    re-derived (DERIVATION_UNVERIFIED).  Nothing else is ever blocked: payloads of a source no approved mapping relates to this
    target (never mapped, or revoked without replacement) can affect no answer about it.

    Which could still matter.  Their content cannot be read, so it is judged only from what is verified: the payload's receipt
    time and the skew allowance (no claim can be timed later than receipt plus the largest of this kernel's allowance and those
    of every derivation of it so far - a later record, forged or not, can never narrow the window an earlier one opened).  Such a payload stops mattering only when that bound proves it (a) superseded - the same source has
    verified evidence for this target, live in the projection (mapping approved, authorised, latest interpretation), already
    happened at ``now`` and established newer - or (b) expired: even its latest possible time has outlived the longest TTL."""
    now_us = to_us(now)
    newest = newest_verified(rows, now_us)
    readers: set[str] = set()                            # sources with a mapping approved now that targets this property
    for mapping_id, spec_json in conn.execute("SELECT mapping_id, spec FROM mapping WHERE mapping_id <= ?", (upto_seq,)):
        m = mapping_from_dict(json.loads(spec_json))
        status = conn.execute("SELECT status FROM mapping_status WHERE mapping_id = ? AND at_seq <= ? ORDER BY at_seq DESC LIMIT 1",
                              (mapping_id, upto_seq)).fetchone()
        if (resource_id, prop) in m.targets and status and status[0] == "approved":
            readers.add(m.source_id)
    uninterpreted: list[int] = []
    unverified = False
    for sid in sorted(readers):
        for seq, received_us, unread, not_verified, skew_us in conn.execute(_UNREADABLE_SQL, {"upto": upto_seq, "sid": sid, "skew": max_future_skew_us}):
            if not could_still_matter(received_us, skew_us, newest.get(sid), now_us, spec.max_ttl_seconds * 1_000_000):
                continue
            if unread:
                uninterpreted.append(seq)
            unverified = unverified or bool(not_verified)
    return tuple(uninterpreted), unverified


def _answer(p: StateProjection) -> tuple:
    """Everything a decision can rest on: the answer, what it is uncertain about, and whether it permits action."""
    return p.status, p.estimate, p.value_range, p.supporting, p.conflicting, p.last_observed, p.uncertainties, p.actionable


def project(conn: sqlite3.Connection, resource_id: str, prop: str, *, now: datetime, upto_seq: int, max_future_skew_us: int = 0) -> StateProjection:
    """Rule 8 and 9's blocking: uninterpreted or unverified evidence that could change the answer (``unreadable_evidence``), and,
    as a second line, an answer that would differ without the observations restored from unverified records - in its value,
    its evidence, its uncertainties or whether it permits action: then it rests on them (their recorded times and reasons
    cannot be trusted to place them, so they are checked by what they do, not by what they claim)."""
    spec = load_property(conn, resource_id, prop, upto_seq)
    rows = load_rows(conn, resource_id, prop, upto_seq)
    quarantined, unverified = ((), False) if spec is None else \
        unreadable_evidence(conn, spec, resource_id, prop, rows, now=now, upto_seq=upto_seq, max_future_skew_us=max_future_skew_us)
    answer = compute_projection(resource_id, prop, spec, rows, now=now, upto_seq=upto_seq, quarantined_raw_seqs=quarantined,
                                derivation_unverified=unverified, uninterpreted_relevant=bool(quarantined))
    if not unverified and any(not r.verified and r.latest_interpretation for r in rows):
        verified_only = compute_projection(resource_id, prop, spec, [r for r in rows if r.verified or not r.latest_interpretation], now=now,
                                           upto_seq=upto_seq, quarantined_raw_seqs=quarantined, uninterpreted_relevant=bool(quarantined))
        if _answer(verified_only) != _answer(answer):
            answer = compute_projection(resource_id, prop, spec, rows, now=now, upto_seq=upto_seq, quarantined_raw_seqs=quarantined,
                                        derivation_unverified=True, uninterpreted_relevant=bool(quarantined))
    return answer
