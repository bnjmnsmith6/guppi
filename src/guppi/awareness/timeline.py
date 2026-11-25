"""DI-1 / M1 (offline awareness): what the kernel says at each replay horizon, and what changed (spec section 5; critique D1).

Derived only; stores nothing; never writes to the kernel.  Every query takes an explicit, timezone-aware ``now``.

D1: the kernel counts agreeing *sources*; it cannot see devices.  Each point names the provenance roots (registry devices) behind
its supporting observations.  When more than one source agrees but all of them share one root, ``same_root_only`` is set and
``actionable`` is False whatever the kernel computed (kept as ``kernel_actionable``).

Bedrock's PR #21 containment: ``observe`` is the single choke point.  Roots count only when recognition verified them, and
``actionable`` needs at least two distinct known roots (one root is never enough in M1)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

from guppi.awareness.replay import verified_roots
from guppi.kernel import Reason, Status
from guppi.kernel.contract import dec_value

_VALUED = (Status.KNOWN, Status.ESTIMATED)
_BECAME = {Status.STALE: "BECAME_STALE", Status.DISPUTED: "BECAME_DISPUTED", Status.UNKNOWN: "BECAME_UNKNOWN",
           Status.INVALID: "BECAME_INVALID"}


@dataclass(frozen=True)
class Point:
    target: tuple
    now: datetime
    upto_seq: int
    status: Status
    estimate: Any
    last_observed: tuple | None
    reasons: tuple
    uncertainties: tuple
    excluded: tuple
    supporting: tuple
    conflicting: tuple
    observed_window: tuple | None
    agreeing_sources: int
    sources: tuple                     # source ids behind the supporting observations, sorted
    roots: tuple                       # their recognition-verified registry devices, sorted ('?' when unverified)
    independent_roots: int
    same_root_only: bool
    kernel_actionable: bool
    actionable: bool


@dataclass(frozen=True)
class Change:
    step: int
    target: tuple
    kind: str
    before: tuple                      # (status, estimate)
    after: tuple
    cites: tuple                       # observation ids the new answer rests on (supporting, conflicting; else the excluded ones)


@dataclass(frozen=True)
class Timeline:
    points: dict                       # target -> (Point per step, ...)
    changes: tuple
    flags: tuple                       # ((step, entity id, GAP | DROPPED | REPORT_REPEATED_UNCHANGED), ...)


def observe(kernel, resource_id: str, prop: str, *, now: datetime, roots: Mapping[str, str], upto_seq: int | None = None,
            steps: Sequence = ()) -> Point:
    """THE choke point: the only M1 caller of ``kernel.project`` and the only reader of the kernel's ``actionable`` (enforced by
    tests/device_intelligence/test_m1_choke_point.py).  A supporting source's root is the caller's root only when recognition
    verified it during ``steps`` (``replay.verified_roots``); otherwise '?'.  ``actionable`` = the kernel's actionable AND at least
    two distinct known roots; any '?' means not actionable.  A single-root answer is never actionable in M1."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    p = kernel.project(resource_id, prop, now=now, upto_seq=upto_seq)
    verified = verified_roots(steps)
    sources = tuple(sorted({kernel.explain(oid).observation["source_id"] for oid in p.supporting}))
    device_roots = tuple(sorted({roots[s] if s in roots and verified.get(s) == roots[s] else "?" for s in sources}))
    independent = len(device_roots) if "?" not in device_roots else 0
    same_root = p.agreeing_sources > 1 and independent <= 1
    kernel_actionable = bool(p.actionable)
    return Point((resource_id, prop), now, p.upto_seq, p.status, p.estimate, p.last_observed, p.reasons, p.uncertainties, p.excluded,
                 p.supporting, p.conflicting, p.observed_window, p.agreeing_sources, sources, device_roots, independent, same_root,
                 kernel_actionable, kernel_actionable and independent >= 2)


def _kind(prev: Point | None, cur: Point, ever_valued: bool) -> str | None:
    before = (prev.status, prev.estimate) if prev else (Status.UNKNOWN, None)
    if (cur.status, cur.estimate) == before:
        return None
    if cur.status in _VALUED:
        return "VALUE_CHANGED" if before[0] in _VALUED or not ever_valued else "RECOVERED"
    return _BECAME[cur.status]


def timeline(kernel, steps: Sequence, targets: Sequence[tuple], roots: Mapping[str, str]) -> Timeline:
    points: dict = {t: [] for t in targets}
    changes, flags = [], []
    prior = None                                        # the last accepted step
    for i, step in enumerate(steps):
        for t in targets:
            cur = observe(kernel, *t, now=step.received_at, roots=roots, upto_seq=step.last_seq, steps=steps[:i + 1])
            history = points[t]
            kind = _kind(history[-1] if history else None, cur, any(p.status in _VALUED for p in history))
            if kind:
                before = (history[-1].status, history[-1].estimate) if history else (Status.UNKNOWN, None)
                changes.append(Change(step.index, t, kind, before, (cur.status, cur.estimate),
                                      (*cur.supporting, *cur.conflicting) or tuple(i for i, _ in cur.excluded)))
            history.append(cur)
        if step.refused is not None:
            continue
        for eid in sorted(step.dropped):
            flags.append((step.index, eid, "DROPPED"))
        if prior is not None:
            for eid in sorted(set(prior.reported) - set(step.reported) - step.dropped):
                flags.append((step.index, eid, "GAP"))
            for eid in sorted(set(prior.reported) & set(step.reported)):
                if step.reported[eid] is not None and step.reported[eid] == prior.reported[eid]:
                    flags.append((step.index, eid, "REPORT_REPEATED_UNCHANGED"))
        prior = step
    return Timeline({t: tuple(v) for t, v in points.items()}, tuple(changes), tuple(flags))


def may_act(point: Point) -> bool:
    """The recomputed, root-based flag for display layers (explain).  Readers outside this module use this accessor, never the
    attribute, so the choke-point guard stays simple."""
    return point.actionable



def observation_reasons(kernel, point: Point) -> tuple[frozenset, tuple]:
    """Per-observation reasons for every observation ``point`` considered, read here so the choke point stays the only kernel reader
    (Bedrock PR #23 carryover).  Returns (known Reason members, unrecognized reason strings): callers must fail closed on the second."""
    known, unknown = set(), set()
    for oid in (*point.supporting, *point.conflicting, *(i for i, _ in point.excluded)):
        for r in kernel.explain(oid).observation.get("reasons") or ():
            try:
                known.add(Reason(r))
            except ValueError:
                unknown.add(str(r))
    return frozenset(known), tuple(sorted(unknown))


def source_descriptions(kernel) -> dict:
    """source id -> the description the (simulated) owner registered it with, read from the kernel ledger."""
    return {e["source_id"]: e["body"].get("description") for e in kernel.events("source_registered")}


@dataclass(frozen=True)
class ObservationDetail:
    obs_id: int
    source_id: str
    value: Any                         # the observed value as the kernel recorded it (None when it could not be typed)
    observed_at: datetime | None       # the latest time the kernel accepts for the event (UTC); None when it has no usable time
    placement: str                     # 'supporting' | 'conflicting' | 'excluded', as the projection placed it
    reason: Reason | str | None        # the exclusion reason ('excluded' only); an unrecognized code stays a string
    # added after Bedrock review of DI-2 (B-BL1, B-S2); read-only copies of what the kernel recorded for this observation
    basis: str | None = None           # the kernel's recorded basis ('measured' | 'estimated' for a hub assumption); None if absent
    received_at: datetime | None = None    # GUPPI's receipt time for the report (UTC)
    reasons: tuple = ()                # the kernel's per-observation reason codes, as recorded (strings)


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def observation_details(kernel, point: Point) -> tuple:
    """DI-2 (offline household awareness, spec 4.2): for every observation ``point`` considered, the source, value and observed time
    the kernel recorded, and where the projection placed it.  Read here so the choke point stays the only kernel reader; DI-2 uses it
    to show each source's own kernel verdict without judging freshness itself.  Sorted by observation id."""
    placed = {i: ("supporting", None) for i in point.supporting}
    placed.update({i: ("conflicting", None) for i in point.conflicting})
    placed.update({i: ("excluded", r) for i, r in point.excluded})
    out = []
    for oid in sorted(placed):
        obs = kernel.explain(oid).observation
        us = obs.get("observed_latest_us")             # never the device's raw claim: a clock-ahead report has none
        try:
            value = dec_value(obs["value"]) if isinstance(obs.get("value"), str) else None
        except (ValueError, KeyError, TypeError):
            value = None
        rec = obs.get("received_at_us")
        out.append(ObservationDetail(oid, obs["source_id"], value, None if us is None else _EPOCH + timedelta(microseconds=us), *placed[oid],
                                     obs.get("basis") if isinstance(obs.get("basis"), str) else None,
                                     _EPOCH + timedelta(microseconds=rec) if isinstance(rec, int) else None,
                                     tuple(str(r) for r in obs.get("reasons") or ())))
    return tuple(out)
