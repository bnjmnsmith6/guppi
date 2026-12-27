"""DI-3 (offline observation tracking): per-source silence across a snapshot sequence, what came after a recorded command, and how
many separate devices stand behind a power answer (docs/integration/DI-3-SPEC.md, section 4).  Structured output plus DI-3's own
closed template table; M1 and DI-2 text is not touched.

A command is never an outcome: every follow-up is ``UNVERIFIED`` (a constant), because GUPPI does not read what a command asked
for, and later evidence that could derive from the command (a hub assumption, the commanded device itself, a media session) is
labeled as such.  Silence counts snapshots and never judges age: the kernel's freshness verdict (DI-2 ``household.staleness``) is
shown beside it, never replaced.  A media session is never power evidence and never a second device.

Reads the kernel only through ``timeline.observe`` / ``timeline.observation_details`` (via ``household.point``) and
``replay.verified_roots``.  Writes nothing, reads no wall clock, picks no winner; no field is actionable."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from guppi.kernel import Reason, Status

from . import household as hh
from . import timeline as tl
from .explain import Line, Scene, _PROP, _q, _time, _value
from .replay import verified_roots

TRACK_TEMPLATES = {
    'TR_SILENT': ('FRESHNESS', "{entity} last reached GUPPI in snapshot {step} ({time}); {n} later accepted snapshots did not include it. This counts snapshots, not age; the kernel's freshness verdict for it is: {verdict}."),
    'TR_SILENT_ASSUMED': ('ESTIMATED', "The hub's assumed state for {entity} last reached GUPPI in snapshot {step} ({time}); {n} later accepted snapshots did not include it. This counts snapshots, not age; the kernel's freshness verdict for it is: {verdict}."),
    'TR_NEVER': ('UNKNOWN', "{entity} has not reached GUPPI in any accepted snapshot ({n} accepted); nothing is known from it."),
    'TR_NEVER_ASSUMED': ('UNKNOWN', "No hub assumption for {entity} has reached GUPPI in any accepted snapshot ({n} accepted)."),
    'TR_SIBLINGS': ('NOTE', "Meanwhile these other sources for {name} kept arriving: {sources}."),
    'TR_REFUSED_AFTER': ('NOTE', "{n} snapshots after that were refused; they are not counted."),
    'TR_CMD': ('COMMAND_RECORDED', "A command was recorded for {entity} ({time}, the hub's time). GUPPI does not read what it asked for, and a command is not evidence of its result."),
    'TR_CMD_NO_TIME': ('COMMAND_RECORDED', "A command was recorded for {entity}, but its time could not be read, so GUPPI cannot tell what came after it."),
    'TR_FU_NOT_TRACKED': ('UNKNOWN', "Outcome unverified: {entity} feeds nothing GUPPI tracks."),
    'TR_FU_TIME_UNKNOWN': ('UNKNOWN', "Outcome unverified: nothing can be placed after a command with no readable time."),
    'TR_FU_NONE': ('UNKNOWN', "Outcome unverified: nothing about {names} reached GUPPI after it."),
    'TR_FU_DERIVED': ('UNKNOWN', "Outcome unverified: everything GUPPI received about {names} after it could derive from the command, as listed above."),
    'TR_FU_SEPARATE': ('NOTE', "Outcome unverified: a separate device reported about {names} after it, as listed above. GUPPI does not know what the command asked for, all of it came through one simulated hub export, and in a simulation this is not a verified physical outcome."),
    'TR_FU_SEPARATE_NOT_COUNTED': ('UNKNOWN', "Outcome unverified: a separate device sent something about {names} after it, but none of it is readable and current, as listed above, so it is not counted as separate evidence."),
    'TR_ITEM_ASSUMED': ('ESTIMATED', "{name} {prop}: the hub assumed {value} ({time}); not measured, and a hub assumption can simply echo a command."),
    'TR_ITEM_MEDIA': ('OBSERVED', "{name} media session: {entity} reported {value} ({time}); a media session is not proof of power and not a separate device."),
    'TR_ITEM_SAME': ('OBSERVED', "{name} {prop}: {entity}, on the commanded device, reported {value} ({time}); the commanded device can echo a command, so this is not separate evidence."),
    'TR_ITEM_UNVERIFIED': ('OBSERVED', "{name} {prop}: {entity} reported {value} ({time}); GUPPI could not confirm which device it came from, so it is not counted as separate."),
    'TR_ITEM_DEVICE_UNKNOWN': ('OBSERVED', "{name} {prop}: {entity} reported {value} ({time}); the commanded device is unknown, so nothing is counted as separate."),
    'TR_ITEM_SEPARATE': ('OBSERVED', "{name} {prop}: {entity}, on a separate device ({device}), reported {value} ({time})."),
    'TR_ITEM_UNREADABLE': ('UNKNOWN', "{name} {prop}: an item from {entity} after the command could not be read ({time})."),
    'TR_PWR_NO_PROP': ('UNKNOWN', "GUPPI has no power property for {name}; a media session is never used instead."),
    'TR_PWR_SEPARATE': ('OBSERVED', "{name} power: current measured reports come from {n} separate devices ({devices}), all through one simulated hub export."),
    'TR_PWR_ONE': ('OBSERVED', "{name} power: current measured reports come from one device ({device}); one device is not independent confirmation."),
    'TR_PWR_UNVERIFIED': ('OBSERVED', "{name} power: a current measured report exists, but GUPPI could not confirm which device it came from."),
    'TR_PWR_ASSUMED': ('ESTIMATED', "{name} power: only the hub's assumption is current; it was not measured, and it counts as no device."),
    'TR_PWR_NOT_CURRENT': ('UNKNOWN', "{name} power: no current agreed power report ({status})."),
    'TR_PWR_MEDIA': ('NOTE', "The media session from {device} ({value}) is not counted: a media session is not independent proof that {name} has power."),
    'TR_PWR_MEDIA_SAME': ('NOTE', "The media session from {device} ({value}) comes from the same device as a power report, so it is not a second, independent confirmation, and it is not counted."),
}
_VERDICT_WORD = {"CURRENT": "current", "DISPUTED": "disputed", "STALE": "too old to describe now", "FRESHNESS_UNCERTAIN": "freshness uncertain",
                 "SUPERSEDED": "replaced by a newer item", "UNREADABLE": "unreadable", "EXCLUDED": "excluded", "NO_REPORT": "no report",
                 "SET_ASIDE": "set aside"}
_STATUS_WORD = {Status.STALE: "too old to describe now", Status.DISPUTED: "sources disagree", Status.INVALID: "unreadable"}
_NOTHING = "nothing current"
TRACK_VOCAB = {"verdict": tuple(_VERDICT_WORD.values()), "status": (_NOTHING, *_STATUS_WORD.values()), "prop": tuple(_PROP.values())}
MEDIA = "media_state"
POWER = "power"
UNVERIFIED = "UNVERIFIED"
_UNREADABLE = (Reason.INVALID, Reason.LATEST_INVALID)
SELF_SEPARATE = "the commanded entity's own report is never on a separate device"
VERDICT_UNKNOWN = "a kernel verdict DI-3 has no word for"


# --------------------------------------------------------------------------- structured output

@dataclass(frozen=True)
class SourceSilence:
    source_id: str
    entity_id: str
    device_id: str                     # the declared device (route)
    target: tuple
    basis: str                         # MEASURED | ASSUMED (an #assumed route)
    verdict: str                       # REPORTING | SILENT | NEVER_REPORTED (arrival only; never an age judgment)
    last_step: int | None              # last accepted step whose ingest included this source
    last_received_at: datetime | None
    silent_steps: int                  # accepted steps after last_step (all accepted steps when never reported)
    refused_steps: int                 # refused steps after last_step: shown, never counted as silence
    siblings: tuple                    # ((source id, basis), ...) other sources of the same resource that arrived after last_step
    kernel_verdict: str                # DI-2 household.staleness verdict at now: the kernel's word, unchanged


@dataclass(frozen=True)
class FollowupItem:
    target: tuple
    source_id: str
    entity_id: str | None
    device_id: str | None              # the source's declared device (route)
    value: Any                         # None when the kernel could not type it
    observed_at: datetime | None
    basis: str                         # MEASURED | ASSUMED (kernel basis; fails closed to ASSUMED)
    relation: str                      # HUB_ASSUMPTION | MEDIA_SESSION | ROOT_UNVERIFIED | DEVICE_UNKNOWN | SAME_DEVICE | SEPARATE_DEVICE
    placement: str                     # supporting | conflicting | excluded (the kernel's placement at now)
    reason: Any                        # the kernel's exclusion reason, if excluded


@dataclass(frozen=True)
class Followup:
    entity_id: str | None              # the entity the hub says the command was for
    at: datetime | None                # the hub's command time, parsed; None when unreadable
    at_text: str | None
    first_step: int
    device_id: str | None              # recognition's device for the entity in first_step; None when unknown or set aside
    resources: tuple                   # resources the entity feeds through its routes
    evidence: str                      # NOT_TRACKED | TIME_UNKNOWN | NONE_AFTER | SEPARATE_DEVICE_AFTER | SEPARATE_NOT_COUNTED | DERIVED_ONLY
    items: tuple                       # FollowupItem, after the command (spec principle 3)
    outcome: str = UNVERIFIED          # always UNVERIFIED: a command is never an outcome


@dataclass(frozen=True)
class MediaItem:
    source_id: str
    entity_id: str | None
    device_id: str | None
    value: Any
    observed_at: datetime | None
    use: str = "NOT_COUNTED"           # a media session is never power evidence


@dataclass(frozen=True)
class PowerBasis:
    resource: str
    verdict: str                       # NO_POWER_PROPERTY | SEPARATE_DEVICES | ONE_DEVICE | UNVERIFIED_DEVICE | ASSUMED_ONLY | NOT_CURRENT
    status: Status | None              # the kernel's power status at now
    devices: tuple                     # verified devices behind measured supporting power observations (KNOWN only)
    media: tuple                       # MediaItem, never counted
    media_same_device: tuple           # media devices that are also in devices


# --------------------------------------------------------------------------- helpers

def line(tid: str, subject=None, **slots) -> Line:
    kind, text = TRACK_TEMPLATES[tid]
    for k, v in slots.items():
        if k in TRACK_VOCAB:
            # exact built-in strings compared from the vocabulary side: a str subclass whose __eq__ returns True is not a word
            if isinstance(v, str):
                v = slots[k] = str.__str__(v)
            if type(v) is not str or not any(str.__eq__(word, v) is True for word in TRACK_VOCAB[k]):
                raise ValueError(f"{tid}: {v!r} is not in the {k} vocabulary")
    if set(re.findall(r"\{(\w+)\}", text)) != set(slots):
        raise ValueError(f"{tid}: slots {sorted(slots)} do not match the template")
    rendered = re.sub(r"\{(\w+)\}", lambda m: slots[m.group(1)], text)        # one pass: slot text is never re-substituted
    return Line(kind, tid, tuple(sorted(slots.items())), rendered, subject)


def _parse(text) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        return None
    return t if t.utcoffset() is not None else None


def _name(scene, resource: str) -> str:
    return _label(scene.names, resource)


def _label(names, resource: str) -> str:
    return _q(names.get(resource, resource))


def _device(scene, did) -> str:
    step = hh.latest_step(scene)
    dv = step.recognition.devices.get(did) if step is not None and did is not None else None
    return dv.name.quoted if dv is not None and dv.name is not None else _q(did or "")


def _basis(detail) -> str:
    return "MEASURED" if detail.basis == "measured" else "ASSUMED"


def _entity_of(scene) -> dict:
    return {r.source_id: eid for (eid, _), r in scene.routes.items()}


def _upto(scene: Scene, now: datetime) -> Scene | None:
    """Spec principle 7 (fix round 1, F2): the scene as it stood at ``now``, the longest prefix of its steps received at or before
    ``now``, taken from DI-2's ``household.upto`` (one cut rule, in one place).  Every DI-3 answer reads only this; DI-2's
    ``household.point`` then reads up to that prefix's last step.

    Early ``now`` (Ben, 2026-11-26): DI-2 refuses a ``now`` before the first receipt with ``household:NOW_BEFORE_FIRST``; DI-3 answers
    it as "nothing yet".  So that one refusal, and a scene with no steps at all, give ``None``: no cut, never an empty scene, and
    every caller answers "nothing yet" itself without handing DI-2 a scene.  Any other refusal is raised."""
    if not scene.steps:
        return None
    try:
        return hh.upto(scene, now)
    except ValueError as refused:
        if str(refused) != hh.NOW_BEFORE_FIRST:
            raise
        return None


def _kernel_word(fresh, sid: str) -> str:
    if fresh is None:
        return "NO_REPORT"                     # no step at or before now: nothing reached the kernel to ask about
    if sid not in fresh:
        raise ValueError(f"{sid}: no kernel verdict")          # F7: never a silent fallback
    return fresh[sid].verdict


# --------------------------------------------------------------------------- 4.1 silence

def silence(scene, *, now: datetime) -> dict:
    hh.check_now(now)
    cut = _upto(scene, now)
    steps = () if cut is None else cut.steps                 # no cut: nothing received yet; routes are the scene's own
    fresh = None if cut is None else hh.staleness(cut, now=now).sources
    accepted = [s for s in steps if s.refused is None]
    refused = [s for s in steps if s.refused is not None]
    arrived = {s.index: {sid for _, sid, _ in s.ingested} for s in accepted}
    latest = accepted[-1].index if accepted else None
    out = {}
    for (eid, assumed), route in sorted(scene.routes.items()):
        sid = route.source_id
        mine = [s for s in accepted if sid in arrived[s.index]]
        last = mine[-1] if mine else None
        after = -1 if last is None else last.index
        later = [s for s in accepted if s.index > after]
        if last is None:
            verdict = "NEVER_REPORTED"
        else:
            verdict = "REPORTING" if last.index == latest else "SILENT"
        sib = {}
        for (_, a2), r2 in scene.routes.items():
            if r2.source_id != sid and r2.target[0] == route.target[0] and any(r2.source_id in arrived[s.index] for s in later):
                sib[r2.source_id] = "ASSUMED" if a2 else "MEASURED"
        out[sid] = SourceSilence(sid, eid, route.device_id, route.target, "ASSUMED" if assumed else "MEASURED", verdict,
                                 None if last is None else last.index, None if last is None else last.received_at,
                                 len(later), sum(1 for s in refused if s.index > after), tuple(sorted(sib.items())),
                                 _kernel_word(fresh, sid))
    return out


def silence_lines(scene, *, now: datetime) -> tuple:
    sil = silence(scene, now=now)
    cut = _upto(scene, now)
    accepted = 0 if cut is None else sum(1 for s in cut.steps if s.refused is None)
    ent = {} if cut is None else _entity_of(cut)               # no cut: every source is NEVER_REPORTED, so no siblings are named
    out = []
    for sid, s in sorted(sil.items()):
        if s.verdict == "NEVER_REPORTED":
            out.append(line("TR_NEVER_ASSUMED" if s.basis == "ASSUMED" else "TR_NEVER", s.target, entity=_q(s.entity_id), n=str(accepted)))
            continue
        if s.verdict != "SILENT":
            continue
        if s.kernel_verdict not in _VERDICT_WORD:
            raise ValueError(f"{sid}: {VERDICT_UNKNOWN}")           # F7: never a silent fallback word
        out.append(line("TR_SILENT_ASSUMED" if s.basis == "ASSUMED" else "TR_SILENT", s.target, entity=_q(s.entity_id),
                        step=str(s.last_step), time=_time(s.last_received_at), n=str(s.silent_steps),
                        verdict=_VERDICT_WORD[s.kernel_verdict]))
        if s.siblings:
            shown = ", ".join(_q(ent.get(x, x)) + (" (the hub's assumption)" if b == "ASSUMED" else "") for x, b in s.siblings)
            out.append(line("TR_SIBLINGS", s.target, name=_name(cut, s.target[0]), sources=shown))      # SILENT: cut exists
        if s.refused_steps:
            out.append(line("TR_REFUSED_AFTER", s.target, n=str(s.refused_steps)))
    return tuple(out)


# --------------------------------------------------------------------------- 4.2 command follow-ups

def _relation(scene, detail, target, commanded, verified, roots, *, entity, commanded_entity) -> str:
    if _basis(detail) != "MEASURED":
        return "HUB_ASSUMPTION"
    if target[1] == MEDIA:
        return "MEDIA_SESSION"
    dev = roots.get(detail.source_id)
    if dev is None or verified.get(detail.source_id) != dev:
        return "ROOT_UNVERIFIED"
    if commanded is None:
        return "DEVICE_UNKNOWN"
    if entity is not None and entity == commanded_entity and dev != commanded:
        raise ValueError(SELF_SEPARATE)                # F6: defense in depth (replay's DEVICE_MISMATCH skip guards it today)
    return "SAME_DEVICE" if dev == commanded else "SEPARATE_DEVICE"


def _readable(it) -> bool:
    return it.value is not None and it.reason not in _UNREADABLE


def _counted(it) -> bool:
    """Spec 4.2 (fix round 1, F1 / G1): a separate-device item counts only when the kernel kept it and could read it."""
    return it.relation == "SEPARATE_DEVICE" and it.placement in ("supporting", "conflicting") and _readable(it)


def followups(scene, *, now: datetime) -> tuple:
    hh.check_now(now)
    scene = _upto(scene, now)
    if scene is None:
        return ()                                              # no step at or before now: no command can have been recorded
    roots = hh.roots_of(scene)
    verified = verified_roots(scene.steps)
    ent = _entity_of(scene)
    targets = sorted({r.target for r in scene.routes.values()})
    details = {}
    seen, out = set(), []
    for step in scene.steps:
        if step.refused is not None:
            continue
        for c in step.commands:
            key = (c.target, c.at)
            if key in seen:
                continue
            seen.add(key)
            view = step.recognition.entities.get(c.target) if c.target is not None else None
            commanded = view.device_id if view is not None and not view.quarantined else None
            resources = tuple(sorted({r.target[0] for (eid, _), r in scene.routes.items() if eid == c.target}))
            at = _parse(c.at)
            if not resources:
                out.append(Followup(c.target, at, c.at, step.index, commanded, (), "NOT_TRACKED", ()))
                continue
            if at is None:
                out.append(Followup(c.target, None, c.at, step.index, commanded, resources, "TIME_UNKNOWN", ()))
                continue
            items = []
            for t in targets:
                if t[0] not in resources:
                    continue
                if t not in details:
                    details[t] = tl.observation_details(scene.kernel, hh.point(scene, t, now))
                for det in details[t]:
                    if det.observed_at is None or det.observed_at <= at:
                        continue
                    if det.received_at is None or det.received_at < step.received_at:
                        continue                       # principle 3: a back-dated command cannot claim an earlier snapshot
                    items.append(FollowupItem(t, det.source_id, ent.get(det.source_id), roots.get(det.source_id), det.value,
                                              det.observed_at, _basis(det),
                                              _relation(scene, det, t, commanded, verified, roots, entity=ent.get(det.source_id),
                                                        commanded_entity=c.target),
                                              det.placement, det.reason))
            if not items:
                evidence = "NONE_AFTER"
            elif any(_counted(i) for i in items):
                evidence = "SEPARATE_DEVICE_AFTER"
            elif any(i.relation == "SEPARATE_DEVICE" for i in items):
                evidence = "SEPARATE_NOT_COUNTED"
            else:
                evidence = "DERIVED_ONLY"
            out.append(Followup(c.target, at, c.at, step.index, commanded, resources, evidence, tuple(items)))
    return tuple(out)


_ITEM = {"HUB_ASSUMPTION": "TR_ITEM_ASSUMED", "MEDIA_SESSION": "TR_ITEM_MEDIA", "SAME_DEVICE": "TR_ITEM_SAME",
         "ROOT_UNVERIFIED": "TR_ITEM_UNVERIFIED", "DEVICE_UNKNOWN": "TR_ITEM_DEVICE_UNKNOWN", "SEPARATE_DEVICE": "TR_ITEM_SEPARATE"}
_SUMMARY = {"NONE_AFTER": "TR_FU_NONE", "DERIVED_ONLY": "TR_FU_DERIVED", "SEPARATE_DEVICE_AFTER": "TR_FU_SEPARATE",
            "SEPARATE_NOT_COUNTED": "TR_FU_SEPARATE_NOT_COUNTED"}


def _item_line(scene, it: FollowupItem) -> Line:
    name, prop, when = _name(scene, it.target[0]), _PROP.get(it.target[1], it.target[1]), _time(it.observed_at)
    entity = _q(it.entity_id or it.source_id)
    if not _readable(it):                                     # an invalid value is never shown as a value (DI-2 rule)
        return line("TR_ITEM_UNREADABLE", it.target, name=name, prop=prop, entity=entity, time=when)
    tid = _ITEM[it.relation]
    slots = {"name": name, "value": _value(it.value), "time": when}
    if tid != "TR_ITEM_MEDIA":
        slots["prop"] = prop
    if tid != "TR_ITEM_ASSUMED":
        slots["entity"] = entity
    if tid == "TR_ITEM_SEPARATE":
        slots["device"] = _device(scene, it.device_id)
    return line(tid, it.target, **slots)


def followup_lines(scene, *, now: datetime) -> tuple:
    fus = followups(scene, now=now)
    if not fus:
        return ()
    scene = _upto(scene, now)                                  # not None: a follow-up exists only after a received step
    out = []
    for fu in fus:
        entity = _q(fu.entity_id or "")
        out.append(line("TR_CMD_NO_TIME", None, entity=entity) if fu.at is None else line("TR_CMD", None, entity=entity, time=_time(fu.at)))
        if fu.evidence == "NOT_TRACKED":
            out.append(line("TR_FU_NOT_TRACKED", None, entity=entity))
            continue
        if fu.evidence == "TIME_UNKNOWN":
            out.append(line("TR_FU_TIME_UNKNOWN", None))
            continue
        out.extend(_item_line(scene, it) for it in fu.items)
        out.append(line(_SUMMARY[fu.evidence], None, names=", ".join(_name(scene, r) for r in fu.resources)))
    return tuple(out)


# --------------------------------------------------------------------------- 4.3 power basis

def power_basis(scene, resource: str, *, now: datetime) -> PowerBasis:
    hh.check_now(now)
    if resource not in hh.resources(scene):
        raise ValueError(hh.RESOURCE_UNKNOWN)
    if (resource, POWER) not in scene.specs:
        return PowerBasis(resource, "NO_POWER_PROPERTY", None, (), (), ())
    scene = _upto(scene, now)
    if scene is None:
        return PowerBasis(resource, "NOT_CURRENT", Status.UNKNOWN, (), (), ())     # no step at or before now
    roots = hh.roots_of(scene)
    verified = verified_roots(scene.steps)
    ent = _entity_of(scene)
    p = hh.point(scene, (resource, POWER), now)
    devices = set()
    if p.status is Status.KNOWN:
        for det in tl.observation_details(scene.kernel, p):
            if det.placement != "supporting" or _basis(det) != "MEASURED":
                continue
            dev = roots.get(det.source_id)
            if dev is not None and verified.get(det.source_id) == dev:
                devices.add(dev)                       # an unverified root is never counted
    if p.status is Status.KNOWN:
        verdict = "SEPARATE_DEVICES" if len(devices) >= 2 else "ONE_DEVICE" if devices else "UNVERIFIED_DEVICE"
    elif p.status is Status.ESTIMATED:
        verdict = "ASSUMED_ONLY"
    else:
        verdict = "NOT_CURRENT"
    media = []
    if (resource, MEDIA) in scene.specs:
        for det in tl.observation_details(scene.kernel, hh.point(scene, (resource, MEDIA), now)):
            if det.placement in ("supporting", "conflicting"):
                media.append(MediaItem(det.source_id, ent.get(det.source_id), roots.get(det.source_id), det.value, det.observed_at))
    devs = tuple(sorted(devices))
    return PowerBasis(resource, verdict, p.status, devs, tuple(media),
                      tuple(sorted({m.device_id for m in media if m.device_id in devices})))


def power_lines(scene, resource: str, *, now: datetime) -> tuple:
    pb = power_basis(scene, resource, now=now)
    name, subj = _label(scene.names, resource), (resource, POWER)      # names only: never a step
    if pb.verdict == "NO_POWER_PROPERTY":
        return (line("TR_PWR_NO_PROP", (resource, None), name=name),)
    scene = _upto(scene, now)
    if scene is None:                                          # S1: no cut, no scene; nothing after now is ever read
        return (line("TR_PWR_NOT_CURRENT", subj, name=name, status=_STATUS_WORD.get(pb.status, _NOTHING)),)
    if pb.verdict == "SEPARATE_DEVICES":
        out = [line("TR_PWR_SEPARATE", subj, name=name, n=str(len(pb.devices)), devices=", ".join(_device(scene, x) for x in pb.devices))]
    elif pb.verdict == "ONE_DEVICE":
        out = [line("TR_PWR_ONE", subj, name=name, device=_device(scene, pb.devices[0]))]
    elif pb.verdict == "UNVERIFIED_DEVICE":
        out = [line("TR_PWR_UNVERIFIED", subj, name=name)]
    elif pb.verdict == "ASSUMED_ONLY":
        out = [line("TR_PWR_ASSUMED", subj, name=name)]
    else:
        out = [line("TR_PWR_NOT_CURRENT", subj, name=name, status=_STATUS_WORD.get(pb.status, _NOTHING))]
    for m in pb.media:
        value = _value(m.value) if m.value is not None else '"unreadable"'
        if m.device_id in pb.devices:
            out.append(line("TR_PWR_MEDIA_SAME", (resource, MEDIA), device=_device(scene, m.device_id), value=value))
        else:
            out.append(line("TR_PWR_MEDIA", (resource, MEDIA), device=_device(scene, m.device_id), value=value, name=name))
    return tuple(out)
