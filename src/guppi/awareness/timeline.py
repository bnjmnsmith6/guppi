"""DI-1 / M1 (offline awareness): what the kernel says at each replay horizon, and what changed (spec section 5; critique D1).

Derived only; stores nothing; never writes to the kernel.  Every query takes an explicit, timezone-aware ``now``.

D1: the kernel counts agreeing *sources*; it cannot see devices.  Each point names the provenance roots (registry devices) behind
its supporting observations.  When more than one source agrees but all of them share one root, ``same_root_only`` is set and
``actionable`` is False whatever the kernel computed (kept as ``kernel_actionable``)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping, Sequence

from guppi.kernel import Status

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
    roots: tuple                       # their declared registry devices, sorted ('?' when a source has no declared root)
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


def observe(kernel, resource_id: str, prop: str, *, now: datetime, roots: Mapping[str, str], upto_seq: int | None = None) -> Point:
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    p = kernel.project(resource_id, prop, now=now, upto_seq=upto_seq)
    sources = tuple(sorted({kernel.explain(oid).observation["source_id"] for oid in p.supporting}))
    device_roots = tuple(sorted({roots.get(s, "?") for s in sources}))
    independent = len(device_roots) if "?" not in device_roots else 0
    same_root = p.agreeing_sources > 1 and independent <= 1
    return Point((resource_id, prop), now, p.upto_seq, p.status, p.estimate, p.last_observed, p.reasons, p.uncertainties, p.excluded,
                 p.supporting, p.conflicting, p.observed_window, p.agreeing_sources, sources, device_roots, independent, same_root,
                 p.actionable, p.actionable and not same_root)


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
    for step in steps:
        for t in targets:
            cur = observe(kernel, *t, now=step.received_at, roots=roots, upto_seq=step.last_seq)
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
