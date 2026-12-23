"""DI-2 (offline household awareness): plain-language answers from a closed template table (docs/integration/DI-2-SPEC.md, 4.4).

"Is <resource> on?" (``is_on``) and "what changed in <room>?" (``changes``), plus registry, staleness and conflict lines.  Every DI-2
line is one registered template with typed slots, filled in one pass; untrusted or configured text appears only JSON-quoted.  M1's
own explanation lines are included verbatim, except that an M1 STALE / OBS_* line whose value is not measured is replaced by DI-2
lines (spec 4.4, decision D-DI2-5; explain.py is not touched).  Playing is never proof of power: a media session never yields a power answer, and a
media-state change is never described as the device turning on or off.  No answer says "is on" / "is off"; the strongest form is
"was reported".  Nothing here writes, reads the wall clock, judges freshness or picks a winner.

M1's renderer and formatting helpers are imported by name (``explain as m1_explain``; ``_q``, ``_time``, ``_age``, ``_value``,
``_line`` for M1's own NOTE_INSTRUCTION, ``_PROP``, ``_WHY``, ``_phrase``) so DI-2 reads exactly like M1 and the choke-point guard,
which matches the attribute ``.explain``, stays simple.  This couples DI-2 to M1's private helpers by choice (spec section 3)."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime

from guppi.kernel import Status

from . import household as hh
from . import timeline as tl
from .explain import VOCAB as M1_VOCAB
from .explain import Explanation, Line, _age, _line, _phrase, _PROP, _q, _time, _value, _WHY
from .explain import explain as m1_explain

TEMPLATES = {
    'HH_SHORT_REPORTED': ('ANSWER', '{name} power was reported {value}; the readings are below.'),
    'HH_SHORT_REPORTED_UNCERTAIN': ('ANSWER', '{name} power was reported {value}, with an uncertainty noted below.'),
    'HH_SHORT_CONFLICT': ('ANSWER', 'Unclear. Readings about {name} power point different ways, and GUPPI does not pick one.'),
    'HH_SHORT_CONFLICT_ASSUMED': ('ANSWER', "Unclear. What GUPPI has about {name} power, including the hub's assumption (not measured), points different ways, and GUPPI does not pick one."),
    'HH_SHORT_STALE': ('ANSWER', 'Not known now. The last power report for {name} said {value}, but it is too old to describe now.'),
    'HH_SHORT_STALE_ASSUMED': ('ANSWER', 'Not known now. The hub last assumed {value} for {name} power; it was not measured, and it is too old to describe now.'),
    'HH_SHORT_ASSUMED': ('ANSWER', 'Not measured. The hub assumes {value} for {name} power; nothing measured it.'),
    'HH_SHORT_PROBABLY': ('ANSWER', 'Not known. Nothing current reports {name} power; other readings suggest it is probably {value}, but nothing has confirmed it.'),
    'HH_SHORT_MAYBE': ('ANSWER', 'Not known. Nothing current reports {name} power; other readings suggest it may be {value}, but nothing has confirmed it.'),
    'HH_SHORT_UNKNOWN': ('ANSWER', 'Not known. GUPPI has no current reading of {name} power and nothing that suggests a value.'),
    'HH_SHORT_NO_POWER': ('ANSWER', 'Not known. GUPPI has no power property for {name}; a media session is not a power reading.'),
    'HH_CONF_SOURCES': ('CONFLICT', 'Conflict about {name} {prop}: sources report different values, and GUPPI does not pick one.'),
    'HH_CONF_SOURCES_ASSUMED': ('CONFLICT', "Conflict about {name} {prop}: the values GUPPI has, including the hub's assumption (not measured), differ, and GUPPI does not pick one."),
    'HH_CONF_READING': ('CONFLICT', 'Conflict about {name} {prop}: a reading and a suggestion point different ways, and GUPPI does not pick one.'),
    'HH_CONF_READING_ASSUMED': ('CONFLICT', "Conflict about {name} {prop}: the hub's assumption (not measured) and a suggestion point different ways, and GUPPI does not pick one."),
    'HH_CONF_SUGGESTIONS': ('CONFLICT', 'Conflict about {name} {prop}: suggestions from different readings point different ways, and GUPPI does not pick one.'),
    'HH_CONF_IDENTITY': ('CONFLICT', 'Conflict: devices {device} and {other} share a strong identifier, so reports from both are set aside.'),
    'HH_SIDE_REPORT': ('OBSERVED', 'Observed: {entity} reported {value} for {name} {prop} ({age}, {time}).'),
    'HH_SIDE_POINT': ('OBSERVED', 'Observed: {name} {prop} reported {value} ({age}, {time}).'),
    'HH_SIDE_POINT_DISPUTED': ('OBSERVED', 'Observed: the sources for {name} {prop} disagree.'),
    'HH_SIDE_POINT_DISPUTED_ASSUMED': ('ESTIMATED', "The sources for {name} {prop}, including the hub's assumption (not measured), disagree."),
    'HH_SIDE_POINT_NONE': ('UNKNOWN', 'No current reading of {name} {prop}.'),
    'HH_SIDE_ASSUMED': ('ESTIMATED', 'Assumed, not measured: the hub assumes {value} for {name} {prop} through {entity} ({age}, {time}).'),
    'HH_SIDE_POINT_ASSUMED': ('ESTIMATED', 'Assumed, not measured: the hub assumes {value} for {name} {prop} ({age}, {time}).'),
    'HH_SIDE_UNREADABLE': ('UNKNOWN', '{entity} sent a value for {name} {prop} that could not be read ({age}, {time}).'),
    'HH_SIDE_INFERRED': ('INFERRED', 'Inferred, not observed: {basis} suggests {name} {prop} {strength} {value}; not confirmed.'),
    'HH_FRESH_DEVICE': ('FRESHNESS', '{device}: {current} of {total} reporting entities current; newest report {age} ({time}).'),
    'HH_FRESH_DEVICE_ASSUMED': ('ESTIMATED', "{device}: {current} of {total} reporting entities current; newest item is the hub's assumption {age} ({time})."),
    'HH_FRESH_DEVICE_NONE': ('FRESHNESS', '{device}: no reports yet.'),
    'HH_FRESH_SOURCE': ('FRESHNESS', '{entity}: {verdict} (last report {age}, {time}).'),
    'HH_FRESH_SOURCE_EXCLUDED': ('FRESHNESS', '{entity}: not used: {reason} (last report {age}, {time}).'),
    'HH_FRESH_SOURCE_ASSUMED': ('FRESHNESS', "{entity}, the hub's assumed state (not measured): {verdict} (last assumption {age}, {time})."),
    'HH_FRESH_SOURCE_EXCLUDED_ASSUMED': ('FRESHNESS', "{entity}, the hub's assumed state (not measured): not used: {reason} (last assumption {age}, {time})."),
    'HH_FRESH_SOURCE_CLOCK': ('FRESHNESS', '{entity}: not used: {reason}; its clock looks wrong, so its time was treated as the receipt time ({time}).'),
    'HH_FRESH_SOURCE_NONE': ('FRESHNESS', '{entity}: no report yet.'),
    'HH_FRESH_SOURCE_ASIDE': ('FRESHNESS', '{entity}: set aside: {why}.'),
    'HH_FRESH_HELD': ('NOTE', "Note: an earlier report from {entity}, received before it was set aside, still counts in the kernel's answer."),
    'HH_FRESH_HELD_ASSUMED': ('NOTE', "Note: an earlier hub assumption for {entity} (not measured), received before it was set aside, still counts in the kernel's answer."),
    'HH_FRESH_FLAG': ('NOTE', 'Note: {entity} {flag}.'),
    'HH_REG_DEVICE': ('REGISTRY', '{device}: {n} entities listed under it by the hub registry: {entities}.'),
    'HH_REG_FEEDS': ('REGISTRY', '{device} feeds {name} {prop}, as declared by the simulated owner; not verified.'),
    'HH_REG_HINT': ('REGISTRY', '{device} shares a strong identifier with an unpaired discovered integration; it is not grouped and adds no evidence.'),
    'HH_REG_HINT_INFERRED': ('INFERRED', 'Inferred, not observed: the shared identifier suggests that integration is probably the same device as {device}; not confirmed, and not grouped.'),
    'HH_REG_NAME_ONLY': ('REGISTRY', '{device} and {other} share only a name; they are not grouped.'),
    'HH_REG_ASIDE': ('REGISTRY', '{entity} is not grouped with any device: {why}.'),
    'HH_REG_BASIS': ('NOTE', "Note: entities are grouped only when the hub registry lists them under one device with a strong identifier; that is one export's word, not checked against the hardware."),
    'HH_ROOM_HEAD': ('ANSWER', 'Reported changes in {room} after {since} up to {now}:'),
    'HH_ROOM_HEAD_ASSUMED': ('ANSWER', "Changes in {room} after {since} up to {now}, including the hub's assumptions (not measured):"),
    'HH_ROOM_NONE': ('ANSWER', 'No reported change in {room} after {since} up to {now}.'),
    'HH_ROOM_UNSURE': ('ANSWER', 'Not known whether anything changed in {room} after {since} up to {now}: a snapshot in this window was refused.'),
    'HH_CHG_FIRST': ('OBSERVED', '{name} {prop}: first reading {after} ({time}).'),
    'HH_CHG_VALUE': ('OBSERVED', '{name} {prop}: reported {before}, then {after} ({time}).'),
    'HH_CHG_VALUE_ASSUMED': ('ESTIMATED', '{name} {prop}: the hub assumed {before} (not measured), then {after} was reported ({time}).'),
    'HH_CHG_RECOVERED': ('OBSERVED', '{name} {prop}: a current reading returned: {after} ({time}).'),
    'HH_CHG_ASSUMED': ('ESTIMATED', '{name} {prop}: the hub now assumes {after}; not measured ({time}).'),
    'HH_CHG_STALE': ('OBSERVED', '{name} {prop}: the last reading became too old to describe now ({time}).'),
    'HH_CHG_STALE_ASSUMED': ('ESTIMATED', "{name} {prop}: the hub's last assumption became too old to describe now; it was not measured ({time})."),
    'HH_CHG_DISPUTED': ('CONFLICT', '{name} {prop}: sources began to disagree, and no value is chosen ({time}).'),
    'HH_CHG_UNKNOWN': ('UNKNOWN', '{name} {prop}: no current reading any more ({time}); this is not the same as off.'),
    'HH_CHG_UNKNOWN_ASSUMED': ('ESTIMATED', "{name} {prop}: the hub's assumption no longer counts, and nothing current replaces it ({time}); this is not the same as off."),
    'HH_CHG_INVALID': ('UNKNOWN', '{name} {prop}: the latest reading could not be read ({time}).'),
    'HH_CHG_INVALID_ASSUMED': ('ESTIMATED', "{name} {prop}: the hub's latest assumed value could not be read; it was not measured ({time})."),
    'HH_NOTE_MEDIA': ('NOTE', 'Note: a media-state change is a change in the media session, not proof that {name} turned on or off.'),
    'HH_ROOM_FLAG': ('NOTE', 'Note: {entity} {flag} ({time}).'),
    'HH_ROOM_ASIDE': ('NOTE', 'Note: reports from {entity} were set aside: {why} ({time}).'),
    'HH_ROOM_COMMAND': ('COMMAND_RECORDED', 'A command was recorded for {entity} ({time}); a command is not evidence of its result.'),
    'HH_ROOM_REFUSED': ('NOTE', 'Note: a snapshot in this window was refused, so a change may have been missed.'),
    'HH_ROOM_CAVEAT': ('NOTE', 'Note: this lists changes in what sources reported, not checked changes in the room; suggestions are not listed as changes.'),
    'HH_ROOM_CAVEAT_ASSUMED': ('NOTE', "Note: this lists changes in what GUPPI received, including the hub's assumptions, not checked changes in the room; suggestions are not listed as changes."),
    'HH_M1_STALE_ASSUMED': ('ESTIMATED', '{name} {prop}: the hub last assumed {value} {age} ({time}); it was not measured, and it is too old to describe now.'),
    'HH_M1_OBS_MEASURED': ('OBSERVED', '{name} {prop} reported {value} ({age}, {time}); measured sources counted: {n}.'),
    'HH_M1_OBS_MEDIA_MEASURED': ('OBSERVED', '{name} media app reports {value} ({age}, {time}); measured sources counted: {n}. This is the media session, not the power state.'),
    'HH_M1_OBS_ASSUMED': ('ESTIMATED', "{name} {prop}: the hub's assumption {value} ({age}, {time}) agrees; it was not measured and is not counted as a source."),
}

VOCAB = {
    'prop': ('media state', 'power', 'power draw'),
    'strength': ('is probably', 'may be'),
    'basis': ('the media session', 'the power draw'),
    'verdict': ('current', 'disputed', 'freshness uncertain', 'replaced by a newer assumption', 'replaced by a newer report',
                'too old to describe now', 'unreadable'),
    'flag': ('had its latest state entry dropped', "re-sent the hub's assumed state with an unchanged time", 're-sent a report with an unchanged time',
             're-sent its state with an unchanged time', 'was missing from the latest snapshot'),
    "why": M1_VOCAB["why"],
    "reason": M1_VOCAB["reason"],
}

ROOM_UNKNOWN = "household:ROOM_UNKNOWN"
TIMESTAMP_AHEAD = "timestamp_ahead_of_receipt"         # the kernel's per-observation reason code for a clock-ahead report
_STRONG_RULES = ("R-MEDIA-POWER", "R-DRAW-POWER", "R-DRAW-LOW")
_WEAK_RULES = ("R-MEDIA-POWER-WEAK", "R-DRAW-POWER-WEAK", "R-DRAW-LOW-WEAK")
_OBS = ("OBS_REPORTED", "OBS_AGREE", "OBS_SAME_DEVICE")
_M1_OBS = (*_OBS, "OBS_MEDIA")                         # M1 value lines replaced when a supporting value is not measured (D-DI2-5)
_INF = ("INF_MEDIA_ON", "INF_MEDIA_MAYBE", "INF_DRAW_ON", "INF_DRAW_OFF", "INF_DRAW_MAYBE_ON", "INF_DRAW_MAYBE_OFF")
_CONFLICT_HEAD = {"SOURCES_DISAGREE": "HH_CONF_SOURCES", "READING_VS_SUGGESTION": "HH_CONF_READING",
                  "SUGGESTIONS_DISAGREE": "HH_CONF_SUGGESTIONS"}
_VERDICT = {"CURRENT": "current", "DISPUTED": "disputed", "STALE": "too old to describe now", "FRESHNESS_UNCERTAIN": "freshness uncertain",
            "SUPERSEDED": "replaced by a newer report", "UNREADABLE": "unreadable"}
_VERDICT_ASSUMED = dict(_VERDICT, SUPERSEDED="replaced by a newer assumption")      # an #assumed source's newer item is an assumption
_FLAG = {"GAP": "was missing from the latest snapshot", "DROPPED": "had its latest state entry dropped",
         "REPORT_REPEATED_UNCHANGED": "re-sent a report with an unchanged time"}
_REPEATED_ASSUMED = "re-sent the hub's assumed state with an unchanged time"
_REPEATED_UNSHOWN = "re-sent its state with an unchanged time"            # the entry reached no route: its basis is not shown
_CHANGE = {"BECAME_DISPUTED": "HH_CHG_DISPUTED"}        # the other kinds are chosen by basis in _change_tid (spec 4.4)


@dataclass(frozen=True)
class Answer:
    short: Line                        # the ANSWER line
    lines: tuple                       # everything below it, in order
    conflicts: tuple = ()              # household.Conflict behind any conflict line
    explanation: Explanation | None = None     # M1's explanation, when the answer includes it


def line(tid: str, subject=None, **slots) -> Line:
    kind, text = TEMPLATES[tid]
    for k, v in slots.items():
        if k in VOCAB:
            # exact built-in strings compared from the vocabulary side: a str subclass whose __eq__ returns True is not a word
            if isinstance(v, str):
                v = slots[k] = str.__str__(v)
            if type(v) is not str or not any(str.__eq__(word, v) is True for word in VOCAB[k]):
                raise ValueError(f"{tid}: {v!r} is not in the {k} vocabulary")
    if set(re.findall(r"\{(\w+)\}", text)) != set(slots):
        raise ValueError(f"{tid}: slots {sorted(slots)} do not match the template")
    rendered = re.sub(r"\{(\w+)\}", lambda m: slots[m.group(1)], text)        # one pass: slot text is never re-substituted
    return Line(kind, tid, tuple(sorted(slots.items())), rendered, subject)


def _name(scene, resource: str) -> str:
    return _q(scene.names.get(resource, resource))


def _device(scene, did: str) -> str:
    step = hh.latest_step(scene)
    dv = step.recognition.devices.get(did) if step is not None else None
    return dv.name.quoted if dv is not None and dv.name is not None else _q(did)


def _why(code: str) -> str:
    return _WHY.get(code, _WHY["DEVICE_CONFLICT"]) if code in _WHY else _WHY["DEVICE_CONFLICT"]


def _flag(scene, step, eid: str, kind: str) -> str:
    """The flag's words.  "re-sent a report" only when that step's entry for ``eid`` was ingested through a measured route; "the
    hub's assumed state" when through an #assumed route; otherwise "its state" (re-check 3 sweep; fails closed)."""
    if kind != "REPORT_REPEATED_UNCHANGED":
        return _FLAG[kind]
    assumed = {r.source_id: a for (_, a), r in scene.routes.items()}
    via = [assumed.get(sid) for e, sid, _ in (step.ingested if step is not None else ()) if e == eid]
    if via and all(v is False for v in via):
        return _FLAG[kind]
    return _REPEATED_ASSUMED if via and all(v is True for v in via) else _REPEATED_UNSHOWN


def _carries_assumption(side) -> bool:
    """A conflict side that shows a hub assumption (spec 4.4): a report side whose basis is not MEASURED, or a projection side whose
    basis is not MEASURED and that has a value or is DISPUTED (a side with no value and no dispute shows nothing)."""
    return side.basis != "MEASURED" and (side.entity_id is not None or side.value is not None or side.status is Status.DISPUTED)


def _change_tid(kind: str, before: tuple, after: tuple, before_basis: str | None, after_basis: str) -> str:
    """Spec 4.4 "Basis of a change": the template for one timeline change, from the basis of its before and after values."""
    if kind in ("VALUE_CHANGED", "RECOVERED") and after[0] is Status.ESTIMATED:
        return "HH_CHG_ASSUMED"
    if kind == "RECOVERED":
        return "HH_CHG_RECOVERED"                       # after is KNOWN: at least one measured supporting claim (kernel rule 6)
    if kind == "VALUE_CHANGED" and before[1] is None:
        return "HH_CHG_FIRST"                           # after is KNOWN, as above
    if kind == "VALUE_CHANGED":
        return "HH_CHG_VALUE" if before_basis == "MEASURED" else "HH_CHG_VALUE_ASSUMED"
    if kind == "BECAME_STALE":
        return "HH_CHG_STALE" if after_basis == "MEASURED" else "HH_CHG_STALE_ASSUMED"
    if kind == "BECAME_UNKNOWN":
        return "HH_CHG_UNKNOWN" if before_basis == "MEASURED" else "HH_CHG_UNKNOWN_ASSUMED"
    if kind == "BECAME_INVALID":
        return "HH_CHG_INVALID" if after_basis == "MEASURED" else "HH_CHG_INVALID_ASSUMED"
    return _CHANGE[kind]


def _parse(text) -> datetime | None:
    try:
        t = datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None
    return t if t is not None and t.utcoffset() is not None else None


# --------------------------------------------------------------------------- registry, staleness and conflict lines

def registry_lines(scene, rooms) -> tuple:
    reg = hh.registry(scene, rooms)
    out = []
    instruction = False
    for did, dev in reg.devices.items():
        name = dev.name.quoted if dev.name is not None else _q(did)
        instruction = instruction or (dev.name is not None and dev.name.instruction_like)
        if dev.entities:
            out.append(line("HH_REG_DEVICE", None, device=name, n=str(len(dev.entities)),
                            entities=", ".join(_q(e.entity_id) for e in dev.entities)))
        for target in dict.fromkeys(t for _, t in dev.feeds):                 # source order, each target once
            out.append(line("HH_REG_FEEDS", target, device=name, name=_name(scene, target[0]), prop=_PROP[target[1]]))
        if dev.hints:
            out.append(line("HH_REG_HINT", None, device=name))                  # the registry fact
            out.append(line("HH_REG_HINT_INFERRED", None, device=name))         # the inference, tagged INFERRED (B-S3)
        for other in dev.name_only:
            if did < other:
                out.append(line("HH_REG_NAME_ONLY", None, device=name, other=_device(scene, other)))
    for e in reg.set_aside:
        out.append(line("HH_REG_ASIDE", None, entity=_q(e.entity_id), why=_why(e.reasons[0])))
    if instruction:
        out.append(_line("NOTE_INSTRUCTION"))
    out.append(line("HH_REG_BASIS"))
    return tuple(out)


def freshness_lines(scene, *, now: datetime, devices=None) -> tuple:
    if isinstance(devices, (str, bytes, bytearray, memoryview)):     # a bare string would be matched as a substring, not as device ids
        raise TypeError("devices must be a collection of device ids, not a single string or bytes")
    if devices is not None:
        # membership from the plain device id side: a str subclass whose __eq__ returns True cannot select every device
        devices = tuple(str.__str__(x) if isinstance(x, str) else x for x in devices)
    scene = hh.at_now(scene, now)              # spec "Answers at now": only what had arrived by now
    f = hh.staleness(scene, now=now)
    latest = hh.latest_step(scene)
    out = []
    for did, dev in f.devices.items():
        if devices is not None and did not in devices:
            continue
        name = _device(scene, did)
        if dev.verdict == "NO_REPORTS":
            out.append(line("HH_FRESH_DEVICE_NONE", None, device=name))
        else:
            # "newest report" only when the newest item is a measured report; an assumption is never called a report (HH-21d)
            tid = "HH_FRESH_DEVICE_ASSUMED" if dev.newest_basis == "ASSUMED" else "HH_FRESH_DEVICE"
            out.append(line(tid, None, device=name, current=str(sum(v == "CURRENT" for _, v in dev.entities)),
                            total=str(len(dev.entities)), age=_age(dev.newest, now), time=_time(dev.newest)))
        flagged, aside = set(), set()
        for s in (x for x in f.sources.values() if x.device_id == did):
            ent = _q(s.entity_id)
            assumed = s.basis != "MEASURED"                                     # the hub's assumed state: labelled, never a report
            if s.verdict == "NO_REPORT":
                if f.entities[s.entity_id] == "NO_REPORT" and s.source_id == min(x.source_id for x in f.sources.values()
                                                                                 if x.entity_id == s.entity_id):
                    out.append(line("HH_FRESH_SOURCE_NONE", s.target, entity=ent))
            elif s.verdict == "SET_ASIDE":
                if (s.entity_id, s.reason) not in aside:                        # set aside per entity: one line, not one per route
                    aside.add((s.entity_id, s.reason))
                    out.append(line("HH_FRESH_SOURCE_ASIDE", s.target, entity=ent, why=_why(s.reason)))
                if s.kernel_verdict == "CURRENT" and (s.entity_id, "HELD", assumed) not in aside:     # one per entity and basis
                    aside.add((s.entity_id, "HELD", assumed))
                    out.append(line("HH_FRESH_HELD_ASSUMED" if assumed else "HH_FRESH_HELD", s.target, entity=ent))
            elif s.verdict == "UNREADABLE" and TIMESTAMP_AHEAD in s.kernel_reasons:
                # clock-ahead report (HH-16b): the kernel reason, and the receipt time the kernel used in place of the device's time
                out.append(line("HH_FRESH_SOURCE_CLOCK", s.target, entity=ent, reason=_phrase(getattr(s.reason, "value", str(s.reason))),
                                time=_time(s.received_at)))
            elif s.verdict == "EXCLUDED":
                out.append(line("HH_FRESH_SOURCE_EXCLUDED_ASSUMED" if assumed else "HH_FRESH_SOURCE_EXCLUDED", s.target, entity=ent,
                                reason=_phrase(getattr(s.reason, "value", str(s.reason))), age=_age(s.observed_at, now),
                                time=_time(s.observed_at)))
            else:
                out.append(line("HH_FRESH_SOURCE_ASSUMED" if assumed else "HH_FRESH_SOURCE", s.target, entity=ent,
                                verdict=(_VERDICT_ASSUMED if assumed else _VERDICT)[s.verdict], age=_age(s.observed_at, now),
                                time=_time(s.observed_at)))
            for flag in s.flags:
                if (s.entity_id, flag) not in flagged:
                    flagged.add((s.entity_id, flag))
                    out.append(line("HH_FRESH_FLAG", s.target, entity=ent, flag=_flag(scene, latest, s.entity_id, flag)))
    return tuple(out)


def _side_lines(scene, c, now) -> list:
    out = []
    for s in c.observed:
        name, prop = _name(scene, s.target[0]), _PROP[s.target[1]]
        when = dict(age=_age(s.observed_at, now), time=_time(s.observed_at))
        if s.entity_id is not None and s.value is None:                     # a value the kernel could not type is never a value
            out.append(line("HH_SIDE_UNREADABLE", s.target, entity=_q(s.entity_id), name=name, prop=prop, **when))
        elif s.entity_id is not None and s.basis != "MEASURED":             # the hub's assumption: ESTIMATED, never OBSERVED
            out.append(line("HH_SIDE_ASSUMED", s.target, entity=_q(s.entity_id), value=_value(s.value), name=name, prop=prop, **when))
        elif s.entity_id is not None:
            out.append(line("HH_SIDE_REPORT", s.target, entity=_q(s.entity_id), value=_value(s.value), name=name, prop=prop, **when))
        elif s.status is Status.DISPUTED:                                   # spec 4.3: OBSERVED only when every contender is measured
            out.append(line("HH_SIDE_POINT_DISPUTED" if s.basis == "MEASURED" else "HH_SIDE_POINT_DISPUTED_ASSUMED", s.target, name=name,
                            prop=prop))
        elif s.value is None:
            out.append(line("HH_SIDE_POINT_NONE", s.target, name=name, prop=prop))
        elif s.basis != "MEASURED":
            out.append(line("HH_SIDE_POINT_ASSUMED", s.target, name=name, prop=prop, value=_value(s.value), **when))
        else:
            out.append(line("HH_SIDE_POINT", s.target, name=name, prop=prop, value=_value(s.value), **when))
    for i in c.inferred:
        out.append(line("HH_SIDE_INFERRED", i.subject, basis="the media session" if i.rule_id.startswith("R-MEDIA") else "the power draw",
                        name=_name(scene, i.subject[0]), prop=_PROP[i.subject[1]],
                        strength="may be" if i.rule_id.endswith("-WEAK") else "is probably", value=_value(i.proposition)))
    return out


def conflict_lines(scene, rooms, *, now: datetime, resource: str | None = None, found: tuple | None = None) -> tuple:
    scene = hh.at_now(scene, now)
    confs = hh.conflicts(scene, rooms, now=now) if found is None else found
    out = []
    for c in confs:
        if c.kind == "IDENTITY":
            if resource is None:
                out.append(line("HH_CONF_IDENTITY", None, device=_device(scene, c.devices[0]), other=_device(scene, c.devices[1])))
            continue
        if resource is not None and c.subject[0] != resource:
            continue
        head = _CONFLICT_HEAD[c.kind]
        if c.kind != "SUGGESTIONS_DISAGREE" and any(_carries_assumption(s) for s in c.observed):
            head += "_ASSUMED"                          # spec 4.3 "Conflict heads": the head never calls an assumption a report
        out.append(line(head, c.subject, name=_name(scene, c.subject[0]), prop=_PROP[c.subject[1]]))
        if not c.observed and not c.inferred:
            basis = hh._point_side(scene, c.subject, now).basis
            out.append(line("HH_SIDE_POINT_DISPUTED" if basis == "MEASURED" else "HH_SIDE_POINT_DISPUTED_ASSUMED", c.subject,
                            name=_name(scene, c.subject[0]), prop=_PROP[c.subject[1]]))
        out += _side_lines(scene, c, now)
    return tuple(out)


# --------------------------------------------------------------------------- "is <resource> on?"

def _short(scene, resource: str, expl: Explanation, confs: tuple, now: datetime) -> Line:
    name, subject = _name(scene, resource), (resource, "power")
    tids = [x.template for x in expl.lines]
    if confs or "DISPUTED" in tids or "CROSSCHECK" in tids:
        assumed = any(_carries_assumption(s) for c in confs if c.subject == subject for s in c.observed)
        return line("HH_SHORT_CONFLICT_ASSUMED" if assumed else "HH_SHORT_CONFLICT", subject, name=name)
    head = expl.headline.template if expl.headline is not None else None
    p = hh.point(scene, subject, now)
    if head in _OBS and p.status in (Status.KNOWN, Status.ESTIMATED):
        tid = "HH_SHORT_REPORTED" if not expl.headline_notes else "HH_SHORT_REPORTED_UNCERTAIN"
        return line(tid, subject, name=name, value=_value(p.estimate))
    if head == "STALE" and p.last_observed:
        measured = hh._point_side(scene, subject, now).basis == "MEASURED"        # spec 4.4: the stale value's own basis
        return line("HH_SHORT_STALE" if measured else "HH_SHORT_STALE_ASSUMED", subject, name=name, value=_value(p.last_observed[0]))
    if head == "EST" and p.status is Status.ESTIMATED:
        return line("HH_SHORT_ASSUMED", subject, name=name, value=_value(p.estimate))
    if head in _INF:
        infs = [i for i in expl.inferences if i.subject == subject]
        strong = [i for i in infs if i.rule_id in _STRONG_RULES]
        weak = [i for i in infs if i.rule_id in _WEAK_RULES]
        if strong:
            return line("HH_SHORT_PROBABLY", subject, name=name, value=_value(strong[0].proposition))
        if weak:
            return line("HH_SHORT_MAYBE", subject, name=name, value=_value(weak[0].proposition))
    return line("HH_SHORT_UNKNOWN", subject, name=name)


def _m1_value_line(scene, x: Line, now: datetime) -> tuple:
    """Spec 4.4 "the one exception to verbatim" (decision D-DI2-5): M1's line ``x``, or the DI-2 lines that replace it when the value
    behind an M1 STALE / OBS_* line is not measured.  explain.py is not touched (HH-44); every other M1 line is returned as is."""
    if x.template != "STALE" and x.template not in _M1_OBS:
        return (x,)
    p = hh.point(scene, x.subject, now)
    name, prop = dict(x.slots)["name"], _PROP[x.subject[1]]
    if x.template == "STALE":
        if hh._point_side(scene, x.subject, now).basis == "MEASURED":         # the same basis rule as SHORT_STALE (spec 4.3)
            return (x,)
        value, at, _ = p.last_observed
        return (line("HH_M1_STALE_ASSUMED", x.subject, name=name, prop=prop, value=_value(value), age=_age(at, now), time=_time(at)),)
    details = hh.supporting_details(scene, p)
    measured = [d for d in details if hh._basis(d) == "MEASURED"]
    assumed = [d for d in details if hh._basis(d) != "MEASURED"]
    if not assumed:
        return (x,)
    out = []
    if measured:                                    # KNOWN needs a measured supporting claim (kernel rule 6); fails closed if not
        at = _newest(measured)
        slots = dict(name=name, value=_value(p.estimate), age=_age(at, now), time=_time(at), n=str(len({d.source_id for d in measured})))
        if x.template == "OBS_MEDIA":
            out.append(line("HH_M1_OBS_MEDIA_MEASURED", x.subject, **slots))
        else:
            out.append(line("HH_M1_OBS_MEASURED", x.subject, prop=prop, **slots))
    at = _newest(assumed)
    out.append(line("HH_M1_OBS_ASSUMED", x.subject, name=name, prop=prop, value=_value(p.estimate), age=_age(at, now), time=_time(at)))
    return tuple(out)


def _newest(details) -> datetime | None:
    """The newest observed time among ``details``; None ("time unknown") when none of them has one."""
    times = [d.observed_at for d in details if d.observed_at is not None]
    return max(times) if times else None


def _m1_lines(scene, expl: Explanation, now: datetime) -> Explanation:
    """M1's explanation with spec 4.4's exception applied; the headline is its replacement's first line when it was replaced."""
    lines, headline = [], expl.headline
    for x in expl.lines:
        new = _m1_value_line(scene, x, now)
        if x is expl.headline:
            headline = new[0]
        lines += new
    return replace(expl, lines=tuple(lines), headline=headline)


def is_on(scene, rooms, resource: str, *, now: datetime) -> Answer:
    hh.check_now(now)
    hh.check_layout(scene, rooms)
    if resource not in hh.resources(scene):
        raise ValueError(hh.RESOURCE_UNKNOWN)
    scene = hh.at_now(scene, now)              # spec "Answers at now": M1's lines read the same bounded scene
    props = {p for r, p in scene.specs if r == resource} | {r.target[1] for r in scene.routes.values() if r.target[0] == resource}
    confs = tuple(c for c in hh.conflicts(scene, rooms, now=now) if c.subject is not None and c.subject[0] == resource)
    feeding = {r.device_id for r in scene.routes.values() if r.target[0] == resource}
    if "power" not in props:
        expl = m1_explain(scene, resource, now=now)
        short = line("HH_SHORT_NO_POWER", (resource, None), name=_name(scene, resource))
    else:
        expl = m1_explain(scene, resource, now=now, prop="power")
        short = _short(scene, resource, expl, confs, now)
    expl = _m1_lines(scene, expl, now)                  # after the short answer, which reads M1's own headline (spec 4.4)
    lines = (*expl.lines, *conflict_lines(scene, rooms, now=now, resource=resource, found=confs),
             *freshness_lines(scene, now=now, devices=feeding))
    return Answer(short, tuple(lines), confs, expl)


# --------------------------------------------------------------------------- "what changed in <room>?"

def _no_rewind(steps: tuple) -> tuple:
    """The steps for the change timeline, with each refused step that carries an earlier receipt stamp (a BACKWARDS refusal)
    evaluated at the latest receipt stamp before it in arrival order.  Such a step ingested nothing, so it must not rewind the
    view to its own earlier stamp and appear as a reported change.  Every other step is returned unchanged."""
    out, latest = [], None
    for s in steps:
        if s.refused is not None and latest is not None and datetime.__lt__(s.received_at, latest):
            s = replace(s, received_at=latest)
        elif latest is None or datetime.__gt__(s.received_at, latest):
            latest = s.received_at
        out.append(s)
    return tuple(out)


def changes(scene, rooms, room: str, *, since: datetime, now: datetime) -> Answer:
    hh.check_now(since)
    hh.check_now(now)
    if datetime.__gt__(since, now):            # base comparison: a datetime subclass cannot skip the refusal
        raise ValueError("since must not be after now")
    layout = hh.check_layout(scene, rooms)
    # compared from the plain layout side: a str subclass whose __eq__ returns True cannot name a room the layout does not have
    if isinstance(room, str):
        room = str.__str__(room)              # the rest of the answer compares and quotes the plain text
    if not isinstance(room, str) or not any(str.__eq__(v, room) is True for v in layout.values()):
        raise ValueError(ROOM_UNKNOWN)
    members = {res for res, r in layout.items() if r == room}
    targets = sorted({r.target for r in scene.routes.values() if r.target[0] in members})
    entities = {eid for (eid, _), r in scene.routes.items() if r.target[0] in members}
    try:
        scene = hh.upto(scene, now)            # spec "Answers at now": names, devices and points as they stood at now
        steps = scene.steps
    except ValueError as refused:
        if str(refused) != hh.NOW_BEFORE_FIRST:
            raise
        steps = ()                             # nothing had arrived by now: no change (no now-function reads this scene)
    window = {s.index: s for s in _no_rewind(steps) if datetime.__lt__(since, s.received_at)}   # base comparison: a datetime subclass cannot widen or hide the window
    timeline = tl.timeline(scene.kernel, _no_rewind(steps), targets, hh.roots_of(scene))
    out = []
    position = {s.index: k for k, s in enumerate(steps)}          # timeline.points hold one point per step, in step order
    for c in timeline.changes:
        if c.step not in window:
            continue
        if steps[position[c.step]].refused is not None:
            continue
        name, prop, at = _name(scene, c.target[0]), _PROP[c.target[1]], _time(window[c.step].received_at)
        series, k = timeline.points[c.target], position[c.step]
        before_basis = hh.point_basis(scene, series[k - 1], c.target) if k > 0 else None
        tid = _change_tid(c.kind, c.before, c.after, before_basis, hh.point_basis(scene, series[k], c.target))
        after = _value(c.after[1])
        if tid in ("HH_CHG_ASSUMED", "HH_CHG_RECOVERED", "HH_CHG_FIRST"):
            out.append(line(tid, c.target, name=name, prop=prop, after=after, time=at))
        elif tid in ("HH_CHG_VALUE", "HH_CHG_VALUE_ASSUMED"):
            out.append(line(tid, c.target, name=name, prop=prop, before=_value(c.before[1]), after=after, time=at))
        else:
            out.append(line(tid, c.target, name=name, prop=prop, time=at))
        if c.target[1] == "media_state":
            out.append(line("HH_NOTE_MEDIA", c.target, name=name))
    changed = bool(out)
    assumed = any(x.kind == "ESTIMATED" for x in out)            # spec 4.4: heading and caveat name the hub's assumptions
    for i, eid, kind in timeline.flags:
        if i in window and eid in entities:
            out.append(line("HH_ROOM_FLAG", None, entity=_q(eid), flag=_flag(scene, window[i], eid, kind), time=_time(window[i].received_at)))
    seen = set()
    for s in window.values():
        for eid, why in s.skipped:
            code = why.split(":", 1)[1].split("+")[0] if why.startswith("QUARANTINED:") else why
            if eid in entities and code in _WHY and (eid, code) not in seen:
                seen.add((eid, code))
                out.append(line("HH_ROOM_ASIDE", None, entity=_q(eid), why=_why(code), time=_time(s.received_at)))
    commands = set()
    for s in window.values():
        for cmd in s.commands:
            if cmd.target in entities and (cmd.target, cmd.at) not in commands:
                commands.add((cmd.target, cmd.at))
                out.append(line("HH_ROOM_COMMAND", None, entity=_q(cmd.target), time=_time(_parse(cmd.at))))
    if any(s.refused is not None for s in window.values()):
        out.append(line("HH_ROOM_REFUSED"))
    out.append(line("HH_ROOM_CAVEAT_ASSUMED" if assumed else "HH_ROOM_CAVEAT"))
    slots = dict(room=_q(room), since=_time(since), now=_time(now))
    refused = any(s.refused is not None for s in window.values())
    # decision D-DI2-1 (spec section 10): a quiet window with a refused snapshot is "not known", never "no reported change"
    short = line(("HH_ROOM_HEAD_ASSUMED" if assumed else "HH_ROOM_HEAD") if changed else "HH_ROOM_UNSURE" if refused else "HH_ROOM_NONE",
                 None, **slots)
    return Answer(short, tuple(out))


