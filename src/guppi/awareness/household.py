"""DI-2 (offline household awareness): registry and grouping confidence, per-source and per-device staleness, and cross-source
conflicts for a simulated household (docs/integration/DI-2-SPEC.md, section 4).  Structured output only; ``answers.py`` words it.

Built on M1 only: recognition from the latest accepted replay step, projections from ``timeline.observe`` (the choke point),
per-observation details from ``timeline.observation_details``, inferences from M1's own explanation (``explain`` imported by
name).  Nothing here writes to the kernel, registers anything, reads the wall clock, judges freshness (the kernel's placement is the
only verdict) or picks a winner.  No field anywhere is actionable.  Grouping is the hub registry's word, never a name; rooms come only
from the reviewed layout, never from device text."""
from __future__ import annotations

import gc

from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType
from typing import Any

from guppi.kernel import Reason, Status

from . import timeline as tl
from .explain import explain as m1_explain
from .recognize import SHARED_IDENTITY_LINKS, DisplayText

LAYOUT_INVALID = "household:LAYOUT_INVALID"
RESOURCE_UNKNOWN = "household:RESOURCE_UNKNOWN"
NOW_BEFORE_FIRST = "household:NOW_BEFORE_FIRST"      # spec "Answers at now": a now before the first receipt
ROOM_MAX = 64
HINT_LINKS = ("SAME_ROOT_ONLY", "CORROBORATED")
_EXCLUDED = {Reason.TTL_EXPIRED: "STALE", Reason.FRESHNESS_UNCERTAIN: "FRESHNESS_UNCERTAIN", Reason.SUPERSEDED: "SUPERSEDED",
             Reason.INVALID: "UNREADABLE", Reason.LATEST_INVALID: "UNREADABLE"}
# when no source of an entity is CURRENT, the entity shows the first of these its sources have (fixed order, not a ranking of truth)
_ENTITY_ORDER = ("DISPUTED", "STALE", "FRESHNESS_UNCERTAIN", "SUPERSEDED", "UNREADABLE", "EXCLUDED", "SET_ASIDE")


@dataclass(frozen=True)
class Grouping:
    level: str                         # STRONG | HINT | NONE (ordinal, never a number)
    basis: str                         # REGISTRY_LISTED | SHARES_IDENTIFIER_WITH_DISCOVERED | NAME_ONLY | an M1 quarantine reason


@dataclass(frozen=True)
class EntityEntry:
    entity_id: str
    device_id: str | None
    grouping: Grouping
    reasons: tuple


@dataclass(frozen=True)
class Hint:
    """A discovered, unpaired record that shares a strong identifier with a registry device (spec 4.1 HINT form): shown beside the
    device, never grouped, adds no evidence."""
    record_id: str                     # the discovered record (e.g. "flow:<id>")
    link: str                          # DI pair status: SAME_ROOT_ONLY | CORROBORATED
    grouping: Grouping                 # always Grouping("HINT", "SHARES_IDENTIFIER_WITH_DISCOVERED")


HINT_GROUPING = Grouping("HINT", "SHARES_IDENTIFIER_WITH_DISCOVERED")


@dataclass(frozen=True)
class DeviceEntry:
    device_id: str
    name: DisplayText | None
    rooms: tuple                       # rooms (from the layout) of the resources its grouped entities feed
    entities: tuple                    # EntityEntry, STRONG only
    hints: tuple                       # Hint entries (spec 4.1 HINT form): shown, never grouped
    name_only: tuple                   # other registry device ids that share only a name
    feeds: tuple                       # ((source id, (resource, property)), ...) declared by the simulated owner, not verified


@dataclass(frozen=True)
class Registry:
    snapshot_id: str | None
    devices: dict                      # device id -> DeviceEntry
    set_aside: tuple                   # EntityEntry with level NONE and an M1 quarantine reason


@dataclass(frozen=True)
class SourceFreshness:
    source_id: str
    entity_id: str
    device_id: str                     # the declared device (route)
    target: tuple
    verdict: str                       # CURRENT | DISPUTED | STALE | FRESHNESS_UNCERTAIN | SUPERSEDED | UNREADABLE | EXCLUDED | NO_REPORT | SET_ASIDE
    kernel_verdict: str                # the kernel's placement alone (differs from verdict only when SET_ASIDE)
    reason: Any                        # kernel exclusion Reason, or the M1 set-aside reason, or None
    observed_at: datetime | None       # observed time of the observation behind the verdict (display only)
    flags: tuple                       # GAP | DROPPED | REPORT_REPEATED_UNCHANGED from the latest accepted step
    basis: str                         # MEASURED | ASSUMED: the route's kind (an entity's #assumed route is ASSUMED); display only
    received_at: datetime | None       # receipt time of the observation behind the verdict (display only)
    kernel_reasons: tuple              # the kernel's per-observation reason codes for that observation (display only)


@dataclass(frozen=True)
class DeviceFreshness:
    device_id: str
    verdict: str                       # CURRENT | PARTLY_CURRENT | NOT_CURRENT | NO_REPORTS
    entities: tuple                    # ((entity id, entity verdict), ...)
    newest: datetime | None            # newest observed time among its sources (display only, never compared)
    newest_basis: str | None           # MEASURED only when every source at that time is MEASURED; else ASSUMED; None if no time


@dataclass(frozen=True)
class Freshness:
    sources: dict                      # source id -> SourceFreshness
    entities: dict                     # entity id -> entity verdict
    devices: dict                      # device id -> DeviceFreshness


@dataclass(frozen=True)
class ObservedSide:
    target: tuple                      # (resource, property) the observation is about
    entity_id: str | None              # set for one source's report; None for a whole projection
    source_id: str | None
    status: Status | None              # the projection's status for a projection side; None for one report
    value: Any                         # None when the kernel could not type it: rendered as unreadable, never as a value
    observed_at: datetime | None
    basis: str                         # MEASURED | ASSUMED (spec 4.3 side basis): an ASSUMED side is never shown as observed


@dataclass(frozen=True)
class Conflict:
    kind: str                          # SOURCES_DISAGREE | READING_VS_SUGGESTION | SUGGESTIONS_DISAGREE | IDENTITY
    subject: tuple | None              # (resource, property); None for IDENTITY
    observed: tuple                    # ObservedSide, never an inference
    inferred: tuple                    # infer.Inference, never a projection
    devices: tuple = ()                # IDENTITY: the two registry device ids


def check_now(now) -> None:
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")


def resources(scene) -> set:
    return {r for r, _ in scene.specs} | {r.target[0] for r in scene.routes.values()}


def check_layout(scene, rooms) -> dict:
    """The reviewed layout: resource id -> room label.  Refused as a whole when any entry is malformed or names an undeclared resource."""
    known = resources(scene)
    # only a plain dict (or subclass) or a read-only proxy over one is read, and only through dict.items: a custom Mapping or
    # UserDict could hide malformed entries through its own items()
    if isinstance(rooms, dict):
        stored = rooms
    elif type(rooms) is MappingProxyType:
        backing = gc.get_referents(rooms)
        if len(backing) != 1 or not isinstance(backing[0], dict):
            raise ValueError(LAYOUT_INVALID)
        stored = backing[0]
    else:
        raise ValueError(LAYOUT_INVALID)
    # base-type reads and exact built-in strings: a dict subclass cannot hide entries through items(), and a str subclass cannot
    # pass a blank or over-long label through strip() / __len__ or match an undeclared resource through __eq__ / __hash__
    items = dict.items(stored)
    layout = {}
    for k, v in items:
        if isinstance(k, str):
            k = str.__str__(k)
        if isinstance(v, str):
            v = str.__str__(v)
        if not (isinstance(k, str) and k in known and isinstance(v, str) and v.strip() and len(v) <= ROOM_MAX):
            raise ValueError(LAYOUT_INVALID)
        layout[k] = v
    return layout


def latest_step(scene):
    accepted = [s for s in scene.steps if s.refused is None]
    return accepted[-1] if accepted else None


def roots_of(scene) -> dict:
    return {r.source_id: r.device_id for r in scene.routes.values()}


def upto(scene, now: datetime):
    """Spec principle "Answers at now": the scene as it stood at ``now``, the longest run of its steps, in arrival order, received at
    or before ``now``.  Arrival order, not the receipt stamp: a step refused as BACKWARDS sits after the later snapshot it followed.
    Returns ``scene`` itself when nothing is cut, so a ``now`` at or after the last receipt reads exactly what it read before.

    A ``now`` before the first receipt of a scene that has receipts is refused here (NOW_BEFORE_FIRST), never cut to an empty scene:
    the kernel's horizon before the first step is not recorded on any step, an empty cut would look like a scene with no receipts,
    and M1's ``explain`` reads every observation when given no step (fail closed, never the later data).  A caller that can answer
    such a ``now`` (``answers.changes``: nothing had arrived) catches this refusal explicitly."""
    check_now(now)
    k = next((i for i, step in enumerate(scene.steps) if datetime.__gt__(step.received_at, now)), None)     # the first step received after now
    if k is None:
        return scene
    if k == 0:
        raise ValueError(NOW_BEFORE_FIRST)
    return replace(scene, steps=tuple(scene.steps[:k]))


def at_now(scene, now: datetime):
    """``upto`` for the functions that read the kernel at ``now`` (kept as the one name they call)."""
    return upto(scene, now)


def point(scene, target: tuple, now: datetime):
    scene = at_now(scene, now)
    return tl.observe(scene.kernel, *target, now=now, roots=roots_of(scene), upto_seq=scene.steps[-1].last_seq if scene.steps else None,
                      steps=scene.steps)


# --------------------------------------------------------------------------- 4.1 registry and grouping

def registry(scene, rooms) -> Registry:
    layout = check_layout(scene, rooms)
    step = latest_step(scene)
    if step is None:
        return Registry(None, {}, ())
    rec = step.recognition
    grouped: dict = {}
    aside = []
    for eid in sorted(rec.entities):
        view = rec.entities[eid]
        if view.quarantined:
            aside.append(EntityEntry(eid, view.device_id, Grouping("NONE", view.quarantine_reasons[0]), tuple(view.quarantine_reasons)))
        elif view.device_id in rec.devices:
            grouped.setdefault(view.device_id, []).append(EntityEntry(eid, view.device_id, Grouping("STRONG", "REGISTRY_LISTED"), ()))
        else:
            aside.append(EntityEntry(eid, view.device_id, Grouping("NONE", "ORPHAN"), ("ORPHAN",)))
    devices = {}
    for did in sorted(rec.devices):
        dv = rec.devices[did]
        mine = tuple(grouped.get(did, ()))
        members = {e.entity_id for e in mine}
        feeds = tuple(sorted((r.source_id, r.target) for (eid, _), r in scene.routes.items() if r.device_id == did and eid in members))
        rooms_of = tuple(sorted({layout[t[0]] for _, t in feeds if t[0] in layout}))
        hints = tuple(Hint(o, s, HINT_GROUPING) for o, s in sorted(dv.links) if not o.startswith("dev:") and s in HINT_LINKS)
        name_only = tuple(sorted(o[4:] for o, s in dv.links if o.startswith("dev:") and s == "AMBIGUOUS"))
        devices[did] = DeviceEntry(did, dv.name, rooms_of, mine, hints, name_only, feeds)
    return Registry(step.snapshot_id, devices, tuple(aside))


# --------------------------------------------------------------------------- 4.2 staleness

def _kernel_verdict(mine: list) -> tuple:
    """(verdict, kernel reason, observed time of the observation behind the verdict)."""
    verdict, reason, det = _kernel_placement(mine)
    return verdict, reason, det.observed_at if det is not None else None


def _kernel_placement(mine: list) -> tuple:
    """(verdict, kernel reason, the observation detail behind the verdict or None)."""
    if not mine:
        return "NO_REPORT", None, None
    for placement, verdict in (("supporting", "CURRENT"), ("conflicting", "DISPUTED")):
        hit = [d for d in mine if d.placement == placement]
        if hit:
            return verdict, None, max(hit, key=lambda d: d.obs_id)
    copies = [d for d in mine if d.reason is not Reason.DUPLICATE]     # a re-delivered copy defers to its original's placement
    newest = max(copies or mine, key=lambda d: d.obs_id)
    return _EXCLUDED.get(newest.reason, "EXCLUDED"), newest.reason, newest


def staleness(scene, *, now: datetime) -> Freshness:
    scene = at_now(scene, now)
    step = latest_step(scene)
    rec = step.recognition if step is not None else None
    flags: dict = {}
    if step is not None:
        for i, eid, kind in tl.timeline(scene.kernel, scene.steps, (), roots_of(scene)).flags:
            if i == step.index:
                flags.setdefault(eid, []).append(kind)
    details = {}
    for target in sorted({r.target for r in scene.routes.values()}):
        details[target] = tl.observation_details(scene.kernel, point(scene, target, now))
    sources = {}
    for (eid, assumed), route in sorted(scene.routes.items()):
        kv, reason, det = _kernel_placement([d for d in details[route.target] if d.source_id == route.source_id])
        verdict = kv
        view = rec.entities.get(eid) if rec is not None else None
        if view is not None and view.quarantined:
            verdict, reason = "SET_ASIDE", view.quarantine_reasons[0]
        elif view is not None and view.device_id != route.device_id:
            verdict, reason = "SET_ASIDE", "DEVICE_MISMATCH"
        sources[route.source_id] = SourceFreshness(route.source_id, eid, route.device_id, route.target, verdict, kv, reason,
                                                   det.observed_at if det is not None else None,
                                                   tuple(sorted(set(flags.get(eid, ())))), "ASSUMED" if assumed else "MEASURED",
                                                   det.received_at if det is not None else None,
                                                   det.reasons if det is not None else ())
    by_entity: dict = {}
    for s in sources.values():
        by_entity.setdefault(s.entity_id, []).append(s.verdict)
    entities = {eid: _entity_verdict(verdicts) for eid, verdicts in sorted(by_entity.items())}
    devices = {}
    for did in sorted({s.device_id for s in sources.values()}):
        mine = sorted({s.entity_id for s in sources.values() if s.device_id == did})
        ev = tuple((e, entities[e]) for e in mine)
        mine_src = [s for s in sources.values() if s.device_id == did]
        times = [s.observed_at for s in mine_src if s.observed_at is not None]
        newest = max(times) if times else None
        # MEASURED only when every source at the newest time is a measured report; otherwise a hub assumption (fails closed)
        at_newest = [s for s in mine_src if s.observed_at == newest] if newest is not None else []
        newest_basis = ("MEASURED" if at_newest and all(s.basis == "MEASURED" for s in at_newest) else "ASSUMED") if newest is not None else None
        devices[did] = DeviceFreshness(did, _device_verdict([v for _, v in ev]), ev, newest, newest_basis)
    return Freshness(sources, entities, devices)


def _entity_verdict(verdicts) -> str:
    """One entity from its sources' verdicts: CURRENT if any source is; else the first of _ENTITY_ORDER present; else NO_REPORT."""
    if "CURRENT" in verdicts:
        return "CURRENT"
    return next((v for v in _ENTITY_ORDER if v in verdicts), "NO_REPORT")


def _device_verdict(vs) -> str:
    """One device from its entities' verdicts (spec 4.2)."""
    if all(v == "NO_REPORT" for v in vs):
        return "NO_REPORTS"
    if all(v == "CURRENT" for v in vs):
        return "CURRENT"
    return "PARTLY_CURRENT" if "CURRENT" in vs else "NOT_CURRENT"


# --------------------------------------------------------------------------- 4.3 conflicts

def _side_of_point(p, target: tuple, details: tuple = ()) -> ObservedSide:
    """A projection side (spec 4.3 "Side basis"): its basis is that of the observation behind its value, failing closed to ASSUMED.
    KNOWN / ESTIMATED: the kernel's status states it; a KNOWN side with an agreeing hub assumption in its support is dated by the newest
    measured supporting observation, not ``observed_window[1]`` (R5-B1, D-DI2-6).  STALE: every excluded observation with the ``last_observed`` value and time
    (from ``details``) must be a measured report, else ASSUMED (a stale hub assumption, or a tie DI-2 does not break).  DISPUTED (no
    value): MEASURED only when every contender (supporting or conflicting) is a measured report (re-check 3 sweep).  Else ASSUMED."""
    if p.status in (Status.KNOWN, Status.ESTIMATED):
        value, at = p.estimate, p.observed_window[1] if p.observed_window else None
        basis = "MEASURED" if p.status is Status.KNOWN else "ASSUMED"
        supporting = [d for d in details if d.placement == "supporting"]
        measured = [d for d in supporting if _basis(d) == "MEASURED"]
        if basis == "MEASURED" and len(measured) < len(supporting):
            # an agreeing hub assumption is among the support: ``observed_window[1]`` is the newest claim of either kind, so a KNOWN
            # side is dated by its newest measured supporting observation (R5-B1, D-DI2-6; principle 1: no assumption's time is shown
            # as an observation time).  None means "time unknown"; no measured support at all fails closed to ASSUMED.
            times = [d.observed_at for d in measured if d.observed_at is not None]
            if measured:
                at = max(times) if times else None
            else:
                basis = "ASSUMED"
    elif p.status is Status.STALE and p.last_observed:
        value, at = p.last_observed[0], p.last_observed[1]
        behind = [d for d in details if d.placement == "excluded" and d.observed_at == at and d.value == value]
        basis = "MEASURED" if behind and all(_basis(d) == "MEASURED" for d in behind) else "ASSUMED"
    elif p.status is Status.DISPUTED:
        contenders = [d for d in details if d.placement in ("supporting", "conflicting")]
        value, at = None, None
        basis = "MEASURED" if contenders and all(_basis(d) == "MEASURED" for d in contenders) else "ASSUMED"
    else:
        value, at, basis = None, None, "ASSUMED"
    return ObservedSide(target, None, None, p.status, value, at, basis)


def point_basis(scene, p, target: tuple) -> str:
    """Spec 4.4 "Basis of a change": the basis of the value behind point ``p`` (any replay horizon), by the section 4.3 side rule;
    for INVALID, the basis of the excluded INVALID / LATEST_INVALID observations behind it.  MEASURED or ASSUMED; fails closed."""
    details = tl.observation_details(scene.kernel, p)
    if p.status is Status.INVALID:
        behind = [d for d in details if d.placement == "excluded" and d.reason in (Reason.INVALID, Reason.LATEST_INVALID)]
        return "MEASURED" if behind and all(_basis(d) == "MEASURED" for d in behind) else "ASSUMED"
    return _side_of_point(p, target, details).basis


def supporting_details(scene, p) -> tuple:
    """The kernel's recorded details of point ``p``'s supporting observations (spec 4.4 "the one exception to verbatim", D-DI2-5):
    ``answers.is_on`` counts and dates only the measured ones in place of M1's OBS_* line when any of them is not measured."""
    return tuple(d for d in tl.observation_details(scene.kernel, p) if d.placement == "supporting")


def _point_side(scene, target: tuple, now: datetime) -> ObservedSide:
    p = point(scene, target, now)
    return _side_of_point(p, target, tl.observation_details(scene.kernel, p))


def _basis(detail) -> str:
    """The kernel's recorded basis for one observation: MEASURED only when it says 'measured' (fails closed to ASSUMED)."""
    return "MEASURED" if detail.basis == "measured" else "ASSUMED"


def conflicts(scene, rooms, *, now: datetime) -> tuple:
    """Every conflict in the household at ``now``: all declared resources are scanned (a resource missing from the layout is still
    scanned, so a layout gap cannot hide a conflict)."""
    check_now(now)
    check_layout(scene, rooms)
    scene = at_now(scene, now)
    entity_of = {r.source_id: eid for (eid, _), r in scene.routes.items()}
    routed = sorted({r.target for r in scene.routes.values()})
    out = []
    for res in sorted(resources(scene)):
        for target in (t for t in routed if t[0] == res):
            p = point(scene, target, now)
            if p.status is Status.DISPUTED:
                # every observation the kernel did not exclude (spec 4.3 Completeness), each with its recorded basis
                sides = tuple(ObservedSide(target, entity_of.get(d.source_id), d.source_id, None, d.value, d.observed_at, _basis(d))
                              for d in tl.observation_details(scene.kernel, p) if d.placement != "excluded")
                out.append(Conflict("SOURCES_DISAGREE", target, sides, ()))
        if not any(link.subject[0] == res for link in scene.links):
            continue
        infs = m1_explain(scene, res, now=now).inferences
        for cross in (i for i in infs if i.rule_id == "R-CROSSCHECK"):
            group = sorted((i for i in infs if i.subject == cross.subject and i.rule_id != "R-CROSSCHECK"), key=lambda i: i.rule_id)
            if "INFERENCES_DISAGREE" in cross.assumptions:
                basis = sorted({b for i in group for b in i.basis})
                observed = tuple(_point_side(scene, b, now) for b in basis)
                out.append(Conflict("SUGGESTIONS_DISAGREE", cross.subject, observed, tuple(group)))
            if any(a.startswith("INFERENCE_DISAGREES_WITH_") for a in cross.assumptions):     # not elif: both conflicts if both
                side = _point_side(scene, cross.subject, now)
                against = tuple(i for i in group if side.value is None or i.proposition != side.value)
                out.append(Conflict("READING_VS_SUGGESTION", cross.subject, (side,), against))
    step = latest_step(scene)
    if step is not None:
        pairs = sorted({tuple(sorted((did, o[4:]))) for did, dv in step.recognition.devices.items() for o, s in dv.links
                        if o.startswith("dev:") and s in SHARED_IDENTITY_LINKS})
        out += [Conflict("IDENTITY", None, (), (), pair) for pair in pairs]
    return tuple(out)
