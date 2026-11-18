"""DI-1 / M1 (offline awareness): plain-language explanations from a closed template set (spec section 7; critique D3, D4, D6;
Bedrock PR #21 containment).

Every line is one registered template with typed slots; untrusted or owner-supplied text appears only JSON-quoted inside a slot.
Projections come only through ``timeline.observe`` (the choke point); the root-based flag only through ``timeline.may_act``.
"independent" appears in exactly one template, used only when that flag holds, i.e. at least two distinct recognition-verified
device roots.  Nothing here writes, reads the wall clock, or names a device's own text."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction
from typing import Any, Mapping

from guppi.kernel import Reason, Status

from . import infer as inf
from . import timeline as tl
from .recognize import NOT_ENROLLED_NOTE, display
from .replay import BACKWARDS
from .snapshot import REFUSAL_CODES

TEMPLATES = {
    "NOTE_NOT_ENROLLED": ("NOTE", "Note: " + NOT_ENROLLED_NOTE + ". Nothing here comes from a real home."),
    "OBS_MEDIA": ("OBSERVED", "{name} media app reports {value} ({age}, {time}). This is the media session, not the power state."),
    "OBS_IS": ("OBSERVED", "{name} {prop} is {value}: reported by {n} independent sources on {roots} different devices ({age}, {time})."),
    "OBS_SAME_DEVICE": ("OBSERVED", "{name} {prop} reported {value} by {n} sources from the same device ({age}, {time})."),
    "OBS_REPORTED": ("OBSERVED", "{name} {prop} reported {value} ({age}, {time})."),
    "EST": ("ESTIMATED", "{name} {prop} assumed {value} by the hub, not measured ({age}, {time})."),
    "STALE": ("OBSERVED", "{name} {prop} last reported {value} {age} ({time}); that reading is too old to describe now."),
    "DISPUTED": ("CONFLICT", "{name} {prop}: sources disagree ({n} reports) and no value is chosen."),
    "CROSSCHECK": ("CONFLICT", "{name} {prop}: these readings and suggestions point different ways, and none is chosen."),
    "UNK_NO_SOURCE": ("UNKNOWN", "GUPPI has no source that reports {name} {prop}."),
    "UNK_NO_DATA": ("UNKNOWN", "GUPPI has no current reading for {name} {prop} ({reason})."),
    "UNK_UNREADABLE": ("UNKNOWN", "The latest report for {name} {prop} could not be read ({reason})."),
    "INF_MEDIA_ON": ("INFERRED", "That suggests {name} is probably on, but nothing has confirmed its power state."),
    "INF_DRAW": ("INFERRED", "A draw of {watts} W against an assumed {threshold} W standby threshold suggests {name} {prop} is probably "
                             "{word}; not confirmed."),
    "INF_CARRIED": ("NOTE", "Note: the inference above carries forward: {reason}."),
    "NOTE_UNCERTAIN": ("NOTE", "Note: {name} {prop} carries an uncertainty: {reason}."),
    "NOTE_CLOCK": ("NOTE", "Note: the device clock behind {name} {prop} looks wrong; its time was treated as the receipt time."),
    "NOTE_TIME_MISSING": ("NOTE", "Note: a report for {name} {prop} had no usable time ({reason}), so it is never treated as current."),
    "NOTE_EXPORTER_CLOCK": ("NOTE", "Note: the snapshot says it was captured after it was received; the exporter clock looks wrong."),
    "NOTE_MEDIA_SILENT": ("NOTE", "Note: an idle or missing media session says nothing reliable about {name} power."),
    "NOTE_NO_THRESHOLD": ("NOTE", "Note: no standby threshold is set for {name}, so its draw says nothing about {prop}."),
    "NOTE_INSTRUCTION": ("NOTE", "Note: text from a device looks like an instruction and was ignored."),
    "NOTE_GAP": ("NOTE", "Note: {entity} was missing from the latest snapshot."),
    "NOTE_DROPPED": ("NOTE", "Note: the latest state entry for {entity} could not be read and was dropped."),
    "NOTE_REPEATED": ("NOTE", "Note: {entity} re-sent a report with an unchanged time; a repeated old reading is still old."),
    "NOTE_QUARANTINE": ("NOTE", "Note: reports from {entity} were set aside: {why}."),
    "NOTE_REFUSED": ("NOTE", "Note: the latest snapshot was refused ({code}) and nothing in it was used."),
    "OWNER": ("OWNER_REPORTED", "The owner recorded {text} ({age}, {time}). An owner report is shown beside the readings and changes "
                                "none of them."),
    "COMMAND": ("COMMAND_RECORDED", "A command was recorded for {entity} ({age}, {time}); a command is not evidence of its result."),
}

_PROP = {"power": "power", "media_state": "media state", "draw_w": "power draw"}
_WHY = {"DEVICE_CONFLICT": "its device is contested", "ORPHAN": "its device is unknown", "UNLISTED": "it has no registry entry",
        "NO_STRONG_IDENTITY": "its device has no strong identifier", "IDENTITY_SHARED": "its device shares an identity with another device",
        "IDENTITY_CHANGED": "its device identity changed", "DEVICE_MISMATCH": "it was declared for a different device"}
_CARRIED = {"same_root_only": "its sources come from one device", "shares_root_with_subject": "it comes from the same device as the reading "
            "it is about"}
_TIME_REASONS = {Reason.MISSING_TIMESTAMP, Reason.TIMESTAMP_NAIVE}


def _reason_phrase(code: str) -> str:
    return _CARRIED.get(code, code.replace("_", " "))


VOCAB = {
    "prop": tuple(_PROP.values()),
    "reason": tuple(sorted({_reason_phrase(r.value) for r in Reason} | set(_CARRIED.values()) | {"no report yet"})),
    "why": tuple(_WHY.values()),
    "code": tuple(sorted(REFUSAL_CODES | {BACKWARDS})),
    "other": (),
    "word": ("on", "off"),
}
_HEADLINE_RANK = {"OBS_IS": 0, "OBS_SAME_DEVICE": 0, "OBS_REPORTED": 0, "OBS_MEDIA": 0, "DISPUTED": 1, "CROSSCHECK": 1, "STALE": 2,
                  "EST": 3, "INF_MEDIA_ON": 4, "INF_DRAW": 4, "UNK_NO_SOURCE": 5, "UNK_NO_DATA": 5, "UNK_UNREADABLE": 5}


@dataclass(frozen=True)
class Scene:
    kernel: Any
    names: Mapping[str, str]          # resource id -> owner-given name (manifest data; quoted, never trusted)
    routes: Mapping                   # (entity id, assumed) -> replay.Route
    links: tuple                      # infer.Link, reviewed configuration
    steps: tuple                      # replay.Step


@dataclass(frozen=True)
class Line:
    kind: str
    template: str
    slots: tuple                      # ((slot, rendered text), ...)
    text: str
    subject: tuple | None


@dataclass(frozen=True)
class Explanation:
    lines: tuple
    headline: Line | None
    inferences: tuple = ()
    status: dict = field(default_factory=dict)     # (resource, property) -> Status, as the choke point returned it


def _q(text: str) -> str:
    shown = display(text)
    return shown.quoted if shown is not None else '""'


def _time(t: datetime | None) -> str:
    return "time unknown" if t is None else t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _age(t: datetime | None, now: datetime) -> str:
    if t is None or t > now:
        return "age unknown"
    s = int((now - t).total_seconds())
    return f"{s} s ago" if s < 60 else f"{s // 60} min ago" if s < 3600 else f"{s // 3600} h ago"


def _value(v) -> str:
    if isinstance(v, bool):
        v = "on" if v else "off"
    elif isinstance(v, Fraction):
        v = f"{float(v):g}"
    return json.dumps(str(v), ensure_ascii=True)


def _num(x) -> str:
    return f"{float(x):g}"


def _line(tid: str, subject=None, **slots) -> Line:
    kind, text = TEMPLATES[tid]
    for k, v in slots.items():
        if k in VOCAB and VOCAB[k] and v not in VOCAB[k]:
            raise ValueError(f"{tid}: {v!r} is not in the {k} vocabulary")
        text = text.replace("{" + k + "}", v)
    return Line(kind, tid, tuple(sorted(slots.items())), text, subject)


def _properties(scene: Scene, resource: str) -> list[str]:
    props = {r.target[1] for r in scene.routes.values() if r.target[0] == resource}
    for link in scene.links:
        props |= {t[1] for t in (link.source, link.subject) if t[0] == resource}
    return sorted(props)


def _obs_reasons(kernel, p) -> set:
    """Per-observation reasons (e.g. a clock ahead of receipt) for every observation the projection considered.  Read-only."""
    out = set()
    for oid in (*p.supporting, *p.conflicting, *(i for i, _ in p.excluded)):
        for r in kernel.explain(oid).observation.get("reasons") or ():
            try:
                out.add(Reason(r))
            except ValueError:
                continue
    return out


def _observation(scene, name, prop, p, routed: bool, now) -> list[Line]:
    subj, ps = (p.target, _PROP[prop])
    latest = p.observed_window[1] if p.observed_window else None
    obs = _obs_reasons(scene.kernel, p)
    reasons = {*p.reasons, *p.uncertainties, *(r for _, r in p.excluded)} | obs
    if p.status is Status.KNOWN:
        if prop == "media_state":
            out = [_line("OBS_MEDIA", subj, name=name, value=_value(p.estimate), age=_age(latest, now), time=_time(latest))]
        elif tl.may_act(p) and p.independent_roots >= 2 and Reason.MEANING_UNCORROBORATED not in p.uncertainties:
            out = [_line("OBS_IS", subj, name=name, prop=ps, value=_value(p.estimate), n=str(p.agreeing_sources),
                         roots=str(p.independent_roots), age=_age(latest, now), time=_time(latest))]
        elif p.same_root_only:
            out = [_line("OBS_SAME_DEVICE", subj, name=name, prop=ps, value=_value(p.estimate), n=str(p.agreeing_sources),
                         age=_age(latest, now), time=_time(latest))]
        else:
            out = [_line("OBS_REPORTED", subj, name=name, prop=ps, value=_value(p.estimate), age=_age(latest, now), time=_time(latest))]
    elif p.status is Status.ESTIMATED:
        out = [_line("EST", subj, name=name, prop=ps, value=_value(p.estimate), age=_age(latest, now), time=_time(latest))]
    elif p.status is Status.STALE and p.last_observed is not None:
        value, at, _ = p.last_observed
        out = [_line("STALE", subj, name=name, prop=ps, value=_value(value), age=_age(at, now), time=_time(at))]
    elif p.status is Status.DISPUTED:
        out = [_line("DISPUTED", subj, name=name, prop=ps, n=str(len(p.supporting) + len(p.conflicting)))]
    elif p.status is Status.INVALID:
        specific = sorted((r.value for r in obs if r is not Reason.INVALID), key=str)
        why = specific[0] if specific else next((r.value for r in (*p.reasons, *(r for _, r in p.excluded)) if r is not Reason.INVALID),
                                                Reason.INVALID.value)
        out = [_line("UNK_UNREADABLE", subj, name=name, prop=ps, reason=_reason_phrase(why))]
    elif not routed:
        out = [_line("UNK_NO_SOURCE", subj, name=name, prop=ps)]
    else:
        unreadable = [r for _, r in p.excluded if r in (Reason.ENUM_NOT_ALLOWED, Reason.VALUE_TYPE_MISMATCH, Reason.VALUE_OUT_OF_RANGE,
                                                       Reason.VALUE_NOT_FINITE, Reason.UNIT_NOT_ACCEPTED, Reason.CODE_NOT_IN_TABLE)]
        if unreadable:
            out = [_line("UNK_UNREADABLE", subj, name=name, prop=ps, reason=_reason_phrase(unreadable[0].value))]
        else:
            why = p.reasons[0].value if p.reasons else "no report yet"
            out = [_line("UNK_NO_DATA", subj, name=name, prop=ps, reason=_reason_phrase(why))]
    if Reason.TIMESTAMP_AHEAD_OF_RECEIPT in reasons:
        out.append(_line("NOTE_CLOCK", subj, name=name, prop=ps))
    for r in sorted(reasons & _TIME_REASONS, key=lambda r: r.value):
        out.append(_line("NOTE_TIME_MISSING", subj, name=name, prop=ps, reason=_reason_phrase(r.value)))
    if p.status in (Status.KNOWN, Status.ESTIMATED):
        for r in sorted(p.uncertainties, key=lambda r: r.value):
            if r is not Reason.TIMESTAMP_AHEAD_OF_RECEIPT and r not in _TIME_REASONS:
                out.append(_line("NOTE_UNCERTAIN", subj, name=name, prop=ps, reason=_reason_phrase(r.value)))
    return out


def _inference_lines(name_of, infs, notes, points) -> list[Line]:
    out = []
    for i in infs:
        name, ps = name_of(i.subject[0]), _PROP[i.subject[1]]
        if i.strength is inf.Strength.CONTRADICTS:
            out.append(_line("CROSSCHECK", i.subject, name=name, prop=ps))
            continue
        if i.rule_id == "R-MEDIA-POWER":
            out.append(_line("INF_MEDIA_ON", i.subject, name=name))
        else:
            out.append(_line("INF_DRAW", i.subject, name=name, prop=ps, watts=_num(i.value), threshold=_num(_threshold(i, points)),
                             word="on" if i.rule_id == "R-DRAW-POWER" else "off"))
        for code in i.uncertainties:
            out.append(_line("INF_CARRIED", i.subject, reason=_reason_phrase(code)))
    for n in notes:
        name, ps = name_of(n.subject[0]), _PROP[n.subject[1]]
        out.append(_line("NOTE_MEDIA_SILENT", n.subject, name=name) if n.code == "MEDIA_SAYS_NOTHING"
                   else _line("NOTE_NO_THRESHOLD", n.subject, name=name, prop=ps))
    return out


def _threshold(i, points):
    return points["__links__"][(i.basis[0], i.subject)]


def _step_notes(scene: Scene, resource: str, roots: Mapping, now: datetime) -> list[Line]:
    out = []
    steps = scene.steps
    entities = {eid for (eid, _), r in scene.routes.items() if r.target[0] == resource}
    accepted = [s for s in steps if s.refused is None]
    if steps and steps[-1].refused is not None:
        out.append(_line("NOTE_REFUSED", None, code=steps[-1].refused))
    if not accepted:
        return out
    last = accepted[-1]
    if "snapshot:CAPTURED_AFTER_RECEIPT" in last.flags:
        out.append(_line("NOTE_EXPORTER_CLOCK", None))
    flags = tl.timeline(scene.kernel, steps, (), roots).flags
    tid = {"GAP": "NOTE_GAP", "DROPPED": "NOTE_DROPPED", "REPORT_REPEATED_UNCHANGED": "NOTE_REPEATED"}
    for index, eid, flag in flags:
        if index == last.index and eid in entities:
            out.append(_line(tid[flag], None, entity=_q(eid)))
    for eid, reason in last.skipped:
        if eid not in entities:
            continue
        codes = reason.split(":", 1)[1].split("+") if reason.startswith("QUARANTINED:") else [reason]
        for code in codes:
            if code in _WHY:
                out.append(_line("NOTE_QUARANTINE", None, entity=_q(eid), why=_WHY[code]))
    rec = last.recognition
    devices = {rec.entities[e].device_id for e in entities if e in rec.entities}
    if any(rec.devices[d].name is not None and rec.devices[d].name.instruction_like for d in devices if d in rec.devices):
        out.append(_line("NOTE_INSTRUCTION", None))
    seen = set()
    for s in accepted:
        for r in s.owner_records:
            key = json.dumps(r, sort_keys=True, default=str)
            if r.get("about") == resource and isinstance(r.get("text"), str) and key not in seen:
                seen.add(key)
                at = _parse(r.get("at"))
                out.append(_line("OWNER", (resource, None), text=_q(r["text"]), age=_age(at, now), time=_time(at)))
        for c in s.commands:
            if c.target in entities:
                at = _parse(c.at)
                out.append(_line("COMMAND", (resource, None), entity=_q(c.target), age=_age(at, now), time=_time(at)))
    return out


def _parse(text) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.utcoffset() is not None else None


def explain(scene: Scene, resource: str, *, now: datetime, prop: str | None = None) -> Explanation:
    """Explain ``resource`` at an explicit, timezone-aware ``now``.  ``prop`` picks the headline's subject (default: power when the
    resource has it).  Deterministic: the same scene and ``now`` give the same lines."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    roots = {r.source_id: r.device_id for r in scene.routes.values()}
    upto = scene.steps[-1].last_seq if scene.steps else None
    routed = {r.target for r in scene.routes.values()}
    targets = sorted({(resource, p) for p in _properties(scene, resource)} | {t for l in scene.links for t in (l.source, l.subject)})
    points = {t: tl.observe(scene.kernel, *t, now=now, roots=roots, upto_seq=upto, steps=scene.steps) for t in targets}

    def name_of(res):
        return _q(scene.names.get(res, res))

    lines = [_line("NOTE_NOT_ENROLLED", None)]
    for p in _properties(scene, resource):
        lines += _observation(scene, name_of(resource), p, points[(resource, p)], (resource, p) in routed, now)
    links = tuple(l for l in scene.links if l.subject[0] == resource)
    infs, notes = inf.infer(points, links)
    lines += _inference_lines(name_of, infs, notes, {"__links__": {(l.source, l.subject): l.threshold for l in links}})
    lines += _step_notes(scene, resource, roots, now)
    props = _properties(scene, resource)
    focus = prop or ("power" if "power" in props else None)
    candidates = [l for l in lines if l.template in _HEADLINE_RANK and (focus is None or l.subject == (resource, focus))]
    headline = min(candidates, key=lambda l: _HEADLINE_RANK[l.template]) if candidates else None
    status = {(resource, p): points[(resource, p)].status for p in props}
    return Explanation(tuple(lines), headline, infs, status)
