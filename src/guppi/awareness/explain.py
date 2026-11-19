"""DI-1 / M1 (offline awareness): plain-language explanations from a closed template set (spec sections 7 and 15; critique D3, D4,
D6; Bedrock PR #21 containment; Bedrock PR #23 must-fixes).

Every line is one registered template with typed slots, filled in a single pass; untrusted or owner-supplied text appears only
JSON-quoted inside a slot.  Every kernel read goes through ``timeline`` (the choke point): projections via ``observe``, the root-based
flag via ``may_act``, observation reasons via ``observation_reasons``, source provenance via ``source_descriptions``.  No line says
"independent": agreement reads "{n} sources on {roots} different devices", only with zero uncertainties, and is followed by a note
that every reading arrives through one hub export.  Numbers are exact.  Unknown reason codes fail closed.  Nothing here writes or
reads the wall clock."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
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
    'NOTE_NOT_ENROLLED': ('NOTE', "Note: simulated configuration; device not enrolled. Nothing here comes from a real home."),
    'NOTE_PROVENANCE_UNKNOWN': ('NOTE', "Note: GUPPI cannot show that every source here is simulated and not enrolled, so nothing here may be taken as describing a real home."),
    'OBS_MEDIA': ('OBSERVED', "{name} media app reports {value} ({age}, {time}). This is the media session, not the power state."),
    'OBS_AGREE': ('OBSERVED', "{name} {prop} reported {value} by {n} sources on {roots} different devices ({age}, {time})."),
    'NOTE_ONE_EXPORT': ('NOTE', "Note: all of these readings arrive through one hub export, so different devices are not different origins."),
    'OBS_SAME_DEVICE': ('OBSERVED', "{name} {prop} reported {value} by {n} sources from the same device ({age}, {time})."),
    'OBS_REPORTED': ('OBSERVED', "{name} {prop} reported {value} ({age}, {time})."),
    'EST': ('ESTIMATED', "{name} {prop} assumed {value} by the hub, not measured ({age}, {time})."),
    'STALE': ('OBSERVED', "{name} {prop} last reported {value} {age} ({time}); that reading is too old to describe now."),
    'DISPUTED': ('CONFLICT', "{name} {prop}: sources disagree ({n} reports) and no value is chosen."),
    'CROSSCHECK': ('CONFLICT', "{name} {prop}: these readings and suggestions point different ways, and none is chosen."),
    'UNK_NO_SOURCE': ('UNKNOWN', "GUPPI has no source that reports {name} {prop}."),
    'UNK_NO_DATA': ('UNKNOWN', "GUPPI has no current reading for {name} {prop} ({absent})."),
    'UNK_UNREADABLE': ('UNKNOWN', "The latest report for {name} {prop} could not be read ({reason})."),
    'INF_MEDIA_ON': ('INFERRED', "The media app reports {value}; a playing session usually means the screen is showing something, which suggests {name} is probably on, but nothing has confirmed its power state."),
    'INF_MEDIA_MAYBE': ('INFERRED', "The media app reports {value}; that suggests {name} may be on, but nothing has confirmed its power state."),
    'INF_DRAW_ON': ('INFERRED', "A draw of {watts} W is at least twice an assumed {threshold} W standby threshold, which suggests {name} {prop} is probably on; not confirmed."),
    'INF_DRAW_OFF': ('INFERRED', "A draw of {watts} W is at most half an assumed {threshold} W standby threshold, which suggests {name} {prop} is probably off; not confirmed."),
    'INF_DRAW_MAYBE_ON': ('INFERRED', "A draw of {watts} W is at least twice an assumed {threshold} W standby threshold, which suggests {name} {prop} may be on; not confirmed."),
    'INF_DRAW_MAYBE_OFF': ('INFERRED', "A draw of {watts} W is at most half an assumed {threshold} W standby threshold, which suggests {name} {prop} may be off; not confirmed."),
    'INF_CARRIED': ('NOTE', "Note: the line above carries forward: {carried}."),
    'NOTE_UNCERTAIN': ('NOTE', "Note: {name} {prop} carries an uncertainty: {reason}."),
    'NOTE_UNKNOWN_REASON': ('NOTE', "Note: a report for {name} {prop} carries a reason GUPPI does not recognize, so it is treated as uncertain."),
    'NOTE_CLOCK': ('NOTE', "Note: the device clock behind {name} {prop} looks wrong; its time was treated as the receipt time."),
    'NOTE_TIME_MISSING': ('NOTE', "Note: a report for {name} {prop} had no usable time ({reason}), so it is never treated as current."),
    'NOTE_EXPORTER_CLOCK': ('NOTE', "Note: the snapshot says it was captured after it was received; the exporter clock looks wrong."),
    'NOTE_MEDIA_SILENT': ('NOTE', "Note: the media session says nothing reliable about {name} power right now."),
    'NOTE_NO_THRESHOLD': ('NOTE', "Note: no standby threshold is set for {name}, so its draw says nothing about {prop}."),
    'NOTE_DRAW_UNCLEAR': ('NOTE', "Note: a draw of {watts} W is too close to the assumed {threshold} W standby threshold to suggest anything about {name} {prop}."),
    'NOTE_DRAW_NOT_USED': ('NOTE', "Note: the power draw reading for {name} was not used to suggest anything about {prop}: {unused}."),
    'NOTE_RULE_OF_THUMB': ('NOTE', "Note: \"probably\" and \"may be\" here come from a fixed rule of thumb, not from measured odds; the rule is uncalibrated."),
    'OBS_R0_MEDIA': ('OBSERVED', "HA still reports {value} (last heard {age}; since {since})."),
    'OBS_R0_MEDIA_OTHER': ('OBSERVED', "HA says the media app reports a state other than playing, paused or idle (last heard {age}; since {since}); that is not a power state."),
    'UNK_R0_NO_CURRENT': ('UNKNOWN', "no current reading since {time}."),
    'NOTE_R0_CLOCK_GAP': ('NOTE', "readings arrived with a clock that disagrees"),
    'NOTE_R0_SECOND_EPOCH': ('NOTE', "Note: a second new epoch was dropped; recovery is a manual r0 erase-trial, not a silent reset."),
    'NOTE_DRAW_INVALID': ('NOTE', "Note: a draw reading for {name} below zero cannot be right and was not used."),
    'NOTE_INSTRUCTION': ('NOTE', "Note: text from a device looks like an instruction and was ignored."),
    'NOTE_GAP': ('NOTE', "Note: {entity} was missing from the latest snapshot."),
    'NOTE_DROPPED': ('NOTE', "Note: the latest state entry for {entity} could not be read and was dropped."),
    'NOTE_REPEATED': ('NOTE', "Note: {entity} re-sent a report with an unchanged time; a repeated old reading is still old."),
    'NOTE_QUARANTINE': ('NOTE', "Note: reports from {entity} were set aside: {why}."),
    'NOTE_REFUSED': ('NOTE', "Note: the latest snapshot was refused ({code}) and nothing in it was used."),
    'OWNER': ('OWNER_REPORTED', "The owner recorded {text} ({age}, {time}). An owner report is shown beside the readings and changes none of them."),
    'COMMAND': ('COMMAND_RECORDED', "A command was recorded for {entity} ({age}, {time}); a command is not evidence of its result."),
}

_PROP = {"power": "power", "media_state": "media state", "draw_w": "power draw"}
_WHY = {"DEVICE_CONFLICT": "its device is contested", "ORPHAN": "its device is unknown", "UNLISTED": "it has no registry entry",
        "NO_STRONG_IDENTITY": "its device has no strong identifier", "IDENTITY_SHARED": "its device shares an identity with another device",
        "IDENTITY_CHANGED": "its device identity changed", "DEVICE_MISMATCH": "it was declared for a different device"}
_UNUSED = {"ESTIMATED": "it is assumed by the hub, not measured", "STALE": "it is too old to describe now",
           "DISPUTED": "its sources disagree", "NOT_EXACT": "it is not an exact number"}
UNRECOGNIZED = "unrecognized_reason"
_CARRIED = {"same_root_only": "its sources come from one device",
            "shares_root_with_subject": "it comes from the same device as the reading it is about",
            "CLOCK_AHEAD": "clock ahead",
            "SEQ_RESET": "sequence reset",
            "POST_WAKE": "post-wake",
            UNRECOGNIZED: "a reason GUPPI does not recognize"}
_TIME_REASONS = {Reason.MISSING_TIMESTAMP, Reason.TIMESTAMP_NAIVE}
_UNREADABLE = (Reason.ENUM_NOT_ALLOWED, Reason.VALUE_TYPE_MISMATCH, Reason.VALUE_OUT_OF_RANGE, Reason.VALUE_NOT_FINITE,
               Reason.UNIT_NOT_ACCEPTED, Reason.CODE_NOT_IN_TABLE)


def _phrase(code: str) -> str:
    return _CARRIED.get(code, code.replace("_", " "))


_REASONS = tuple(sorted({_phrase(r.value) for r in Reason}))
VOCAB = {
    "prop": ("power", "media state", "power draw"),
    "reason": _REASONS,
    "carried": tuple(sorted(set(_REASONS) | set(_CARRIED.values()))),
    "absent": tuple(sorted(set(_REASONS) | {"no report yet"})),
    "why": tuple(_WHY.values()),
    "code": tuple(sorted(REFUSAL_CODES | {BACKWARDS})),
    "unused": tuple(sorted(_UNUSED.values())),
}
_DRAW_TEMPLATES = {"R-DRAW-POWER": "INF_DRAW_ON", "R-DRAW-LOW": "INF_DRAW_OFF",
                   "R-DRAW-POWER-WEAK": "INF_DRAW_MAYBE_ON", "R-DRAW-LOW-WEAK": "INF_DRAW_MAYBE_OFF"}
_HEADLINE_RANK = {"OBS_AGREE": 0, "OBS_SAME_DEVICE": 0, "OBS_REPORTED": 0, "OBS_MEDIA": 0, "DISPUTED": 1, "CROSSCHECK": 1, "STALE": 2,
                  "EST": 3, "INF_MEDIA_ON": 4, "INF_MEDIA_MAYBE": 4, "INF_DRAW_ON": 4, "INF_DRAW_OFF": 4,
                  "INF_DRAW_MAYBE_ON": 4, "INF_DRAW_MAYBE_OFF": 4,
                  "UNK_NO_SOURCE": 5, "UNK_NO_DATA": 5, "UNK_UNREADABLE": 5}


@dataclass(frozen=True)
class Scene:
    kernel: Any
    names: Mapping[str, str]          # resource id -> owner-given name (manifest data; quoted, never trusted)
    routes: Mapping                   # (entity id, assumed) -> replay.Route
    links: tuple                      # infer.Link, reviewed configuration
    steps: tuple                      # replay.Step
    specs: Mapping = field(default_factory=dict)     # (resource, property) -> property spec; links are checked against it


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
    headline_notes: tuple = ()                     # the notes printed directly after the headline, about its subject


def exact_number(x) -> str:
    """Exact decimal text for a terminating number; anything else is refused, never rounded (Bedrock PR #23 must-fix 2)."""
    f = Fraction(x)
    sign, f = ("-" if f < 0 else ""), abs(f)
    d, twos, fives = f.denominator, 0, 0
    while d % 2 == 0:
        d, twos = d // 2, twos + 1
    while d % 5 == 0:
        d, fives = d // 5, fives + 1
    if d != 1:
        raise ValueError("not a terminating decimal")
    places = max(twos, fives)
    scaled = f * 10 ** places
    digits = str(scaled.numerator // scaled.denominator).rjust(places + 1, "0")
    return sign + (digits if places == 0 else digits[:-places] + "." + digits[-places:])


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
        v = exact_number(v)
    return json.dumps(str(v), ensure_ascii=True)


def _line(tid: str, subject=None, **slots) -> Line:
    kind, text = TEMPLATES[tid]
    for k, v in slots.items():
        if k in VOCAB and v not in VOCAB[k]:
            raise ValueError(f"{tid}: {v!r} is not in the {k} vocabulary")
    wanted = set(re.findall(r"\{(\w+)\}", text))
    if wanted != set(slots):
        raise ValueError(f"{tid}: slots {sorted(slots)} do not match {sorted(wanted)}")
    rendered = re.sub(r"\{(\w+)\}", lambda m: slots[m.group(1)], text)            # one pass: slot text is never re-substituted
    return Line(kind, tid, tuple(sorted(slots.items())), rendered, subject)


def _properties(scene: Scene, resource: str) -> list[str]:
    props = {r.target[1] for r in scene.routes.values() if r.target[0] == resource}
    for link in scene.links:
        props |= {t[1] for t in (link.source, link.subject) if t[0] == resource}
    return sorted(props)


def _observation(name, prop, p, obs: frozenset, unknown: tuple, routed: bool, now) -> list[Line]:
    subj, ps = (p.target, _PROP[prop])
    latest = p.observed_window[1] if p.observed_window else None
    reasons = {*p.reasons, *p.uncertainties, *(r for _, r in p.excluded)} | obs
    when = {"age": _age(latest, now), "time": _time(latest)}
    out = []
    if p.status is Status.KNOWN:
        if prop == "media_state":
            out = [_line("OBS_MEDIA", subj, name=name, value=_value(p.estimate), **when)]
        elif (tl.may_act(p) and p.independent_roots >= 2 and p.agreeing_sources >= p.independent_roots and not p.uncertainties
              and not unknown and not obs):                     # ADV-84: no per-observation reason either
            out = [_line("OBS_AGREE", subj, name=name, prop=ps, value=_value(p.estimate), n=str(p.agreeing_sources),
                         roots=str(p.independent_roots), **when),
                   _line("NOTE_ONE_EXPORT", subj)]
        elif p.same_root_only:
            out = [_line("OBS_SAME_DEVICE", subj, name=name, prop=ps, value=_value(p.estimate), n=str(p.agreeing_sources), **when)]
        else:
            out = [_line("OBS_REPORTED", subj, name=name, prop=ps, value=_value(p.estimate), **when)]
    elif p.status is Status.ESTIMATED:
        out = [_line("EST", subj, name=name, prop=ps, value=_value(p.estimate), **when)]
    elif p.status is Status.STALE and p.last_observed is not None:
        value, at, _ = p.last_observed
        out = [_line("STALE", subj, name=name, prop=ps, value=_value(value), age=_age(at, now), time=_time(at))]
    elif p.status is Status.DISPUTED:
        out = [_line("DISPUTED", subj, name=name, prop=ps, n=str(len(p.supporting) + len(p.conflicting)))]
    elif p.status is Status.INVALID:
        specific = sorted(r.value for r in obs if r is not Reason.INVALID)
        why = specific[0] if specific else next((r.value for r in (*p.reasons, *(r for _, r in p.excluded)) if r is not Reason.INVALID),
                                                Reason.INVALID.value)
        out = [_line("UNK_UNREADABLE", subj, name=name, prop=ps, reason=_phrase(why))]
    elif not routed:
        out = [_line("UNK_NO_SOURCE", subj, name=name, prop=ps)]
    else:
        unreadable = [r for _, r in p.excluded if r in _UNREADABLE]
        if unreadable:
            out = [_line("UNK_UNREADABLE", subj, name=name, prop=ps, reason=_phrase(unreadable[0].value))]
        else:
            out = [_line("UNK_NO_DATA", subj, name=name, prop=ps, absent=_phrase(p.reasons[0].value) if p.reasons else "no report yet")]
    if unknown:
        out.append(_line("NOTE_UNKNOWN_REASON", subj, name=name, prop=ps))
    if p.status in (Status.KNOWN, Status.ESTIMATED):
        for r in sorted(p.uncertainties, key=lambda r: r.value):
            if r is not Reason.TIMESTAMP_AHEAD_OF_RECEIPT and r not in _TIME_REASONS:
                out.append(_line("NOTE_UNCERTAIN", subj, name=name, prop=ps, reason=_phrase(r.value)))
    if Reason.TIMESTAMP_AHEAD_OF_RECEIPT in reasons:
        out.append(_line("NOTE_CLOCK", subj, name=name, prop=ps))
    for r in sorted(reasons & _TIME_REASONS, key=lambda r: r.value):
        out.append(_line("NOTE_TIME_MISSING", subj, name=name, prop=ps, reason=_phrase(r.value)))
    return out


def _inference_lines(name_of, infs, notes) -> list[Line]:
    out = []
    rule_of_thumb = False
    for i in infs:
        name, ps = name_of(i.subject[0]), _PROP[i.subject[1]]
        if i.strength is inf.Strength.CONTRADICTS:
            out.append(_line("CROSSCHECK", i.subject, name=name, prop=ps))
        elif i.rule_id == "R-MEDIA-POWER":
            out.append(_line("INF_MEDIA_ON", i.subject, name=name, value=_value(i.value)))
        elif i.rule_id == "R-MEDIA-POWER-WEAK":
            out.append(_line("INF_MEDIA_MAYBE", i.subject, name=name, value=_value(i.value)))
        else:
            out.append(_line(_DRAW_TEMPLATES[i.rule_id], i.subject, name=name, prop=ps,
                             watts=exact_number(i.value), threshold=exact_number(i.threshold)))
        for code in i.uncertainties:
            out.append(_line("INF_CARRIED", i.subject, carried=_phrase(code)))
        if i.strength is inf.Strength.SUGGESTS and not rule_of_thumb:
            out.append(_line("NOTE_RULE_OF_THUMB", i.subject))            # once, right after the first suggestion
            rule_of_thumb = True
    for n in notes:
        name, ps = name_of(n.subject[0]), _PROP[n.subject[1]]
        if n.code == "MEDIA_SAYS_NOTHING":
            out.append(_line("NOTE_MEDIA_SILENT", n.subject, name=name))
        elif n.code == "NO_THRESHOLD":
            out.append(_line("NOTE_NO_THRESHOLD", n.subject, name=name, prop=ps))
        elif n.code == "DRAW_UNCLEAR":
            out.append(_line("NOTE_DRAW_UNCLEAR", n.subject, name=name, prop=ps, watts=exact_number(n.value),
                             threshold=exact_number(n.threshold)))
        elif n.code == "DRAW_INVALID":
            out.append(_line("NOTE_DRAW_INVALID", n.subject, name=name))
        elif n.code == "DRAW_NOT_USED":
            out.append(_line("NOTE_DRAW_NOT_USED", n.subject, name=name, prop=ps, unused=_UNUSED[n.value]))
        else:
            raise ValueError(f"unknown rule note {n.code!r}")
    return out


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


def _provenance_line(scene: Scene) -> Line:
    """C4, derived: the not-enrolled note only when every routed source's ledger record carries it; otherwise a warning."""
    described = tl.source_descriptions(scene.kernel)
    sources = {r.source_id for r in scene.routes.values()}
    ok = bool(sources) and all(isinstance(described.get(s), str) and NOT_ENROLLED_NOTE in described[s] for s in sources)
    return _line("NOTE_NOT_ENROLLED" if ok else "NOTE_PROVENANCE_UNKNOWN", None)


def explain(scene: Scene, resource: str, *, now: datetime, prop: str | None = None) -> Explanation:
    """Explain ``resource`` at an explicit, timezone-aware ``now``.  ``prop`` picks the headline's subject (default: power when the
    resource has it).  Deterministic: the same scene and ``now`` give the same lines."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    inf.check_links(scene.links, scene.specs)
    roots = {r.source_id: r.device_id for r in scene.routes.values()}
    upto = scene.steps[-1].last_seq if scene.steps else None
    routed = {r.target for r in scene.routes.values()}
    props = _properties(scene, resource)
    targets = sorted({(resource, p) for p in props} | {t for l in scene.links for t in (l.source, l.subject)})
    points, reasons = {}, {}
    for t in targets:
        p = tl.observe(scene.kernel, *t, now=now, roots=roots, upto_seq=upto, steps=scene.steps)
        reasons[t] = tl.observation_reasons(scene.kernel, p)
        points[t] = p

    def name_of(res):
        return _q(scene.names.get(res, res))

    lines = [_provenance_line(scene)]
    for p in props:
        t = (resource, p)
        lines += _observation(name_of(resource), p, points[t], *reasons[t], t in routed, now)
    # an unrecognized reason is carried into every inference read from that point (fail closed)
    carried_points = {t: replace(p, uncertainties=(*p.uncertainties, UNRECOGNIZED)) if reasons[t][1] else p for t, p in points.items()}
    links = tuple(l for l in scene.links if l.subject[0] == resource)
    infs, notes = inf.infer(carried_points, links)
    lines += _inference_lines(name_of, infs, notes)
    lines += _step_notes(scene, resource, roots, now)
    focus = prop or ("power" if "power" in props else None)
    candidates = [l for l in lines if l.template in _HEADLINE_RANK and (focus is None or l.subject == (resource, focus))]
    headline = min(candidates, key=lambda l: _HEADLINE_RANK[l.template]) if candidates else None
    beside = []
    if headline is not None:
        for nxt in lines[lines.index(headline) + 1:]:
            if nxt.kind != "NOTE" or nxt.subject != headline.subject:
                break
            beside.append(nxt)
    status = {(resource, p): points[(resource, p)].status for p in props}
    return Explanation(tuple(lines), headline, infs, status, tuple(beside))
