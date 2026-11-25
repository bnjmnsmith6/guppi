"""DI-2: scenarios written AFTER the code to close gaps the mutation run found (post-code, disclosed).  Test code only.
Each scenario is a schedule plus the questions asked of it; ``render`` returns every rendered line, in order, for comparison with the
reviewed golden file ``fixtures/di2/postcode_golden.json``."""
from __future__ import annotations

import json

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers


def _devices_with(dev_id: str, **change) -> list:
    out = json.loads(json.dumps(list(h.DEVICES.values())))
    for d in out:
        if d["id"] == dev_id:
            d.update(change)
    return out


def _without(states, *eids):
    return [s for s in states if s["entity_id"] not in eids]


def _rich():
    s2 = _without(h.fresh_all(h.at(60), media="paused", lamp_c="on"), "sensor.plug_b_power")
    s3 = _without(h.fresh_all(h.at(195), media="paused", draw="75"), "light.lamp_e", "light.lamp_c", "binary_sensor.plug_b_load")
    s3 += [h.st("light.lamp_c", "on", h.at(60)),                                          # re-sent unchanged: REPORT_REPEATED_UNCHANGED
           h.st("binary_sensor.plug_b_load", "on", h.at(195)), h.st("binary_sensor.plug_b_load", "off", h.at(195))]   # DROPPED
    return [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_c=None), sid="s1")), (h.at(65), h.snap(s2, sid="s2")),
            (h.at(200), h.snap(s3, sid="s3"))]


def _identity_changed():
    return [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")),
            (h.at(35), h.snap(h.fresh_all(h.at(30)), sid="s2", devices=_devices_with("dev_tv_a", identifiers=[["cast", "00000000-0000-4000-8000-0000000000ff"]])))]


def _shared_uuid():
    return [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1", devices=_devices_with("dev_spk_d", identifiers=[["cast", h.UUID_TV]])))]


def _entities(**moved) -> list:
    return [{"entity_id": e, "device_id": moved.get(e, d), "platform": "x"} for e, d in h.ENTITY_DEVICE.items()]


def _one(states, sid="s1"):
    return [(h.at(5), h.snap(states, sid=sid))]


SCENARIOS = {
    # name: (schedule builder, [(question, args)])
    "rich_living_room": (_rich, [("changes", ("living room", 1, 200)), ("changes", ("living room", 65, 200)),
                                 ("changes", ("living room", 65, 65)), ("changes", ("bedroom", 1, 200)),
                                 ("freshness", 200), ("is_on", ("tv_a", 200)), ("conflicts", 200)]),
    "identity_changed": (_identity_changed, [("changes", ("living room", 10, 40)), ("freshness", 40), ("registry", None),
                                             ("is_on", ("tv_a", 40))]),
    "shared_uuid": (_shared_uuid, [("conflicts", 10), ("registry", None), ("is_on", ("tv_a", 10)), ("freshness", 10)]),
    "draw_only_80": (lambda: _one(h.fresh_all(h.at(0), media=None, load=None, draw="80")), [("is_on", ("tv_a", 10))]),
    "draw_only_0": (lambda: _one(h.fresh_all(h.at(0), media=None, load=None, draw="0")), [("is_on", ("tv_a", 10))]),
    "draw_only_9": (lambda: _one(h.fresh_all(h.at(0), media=None, load=None, draw="9")), [("is_on", ("tv_a", 10))]),
    "draw_only_11": (lambda: _one(h.fresh_all(h.at(0), media=None, load=None, draw="11")), [("is_on", ("tv_a", 10))]),
    "lamp_assumed_only": (lambda: _one(_without(h.fresh_all(h.at(0)), "light.lamp_c") + [h.st("light.lamp_c", "on", h.at(0), assumed=True)]),
                          [("is_on", ("lamp_c", 10)), ("freshness", 10)]),
    "power_sources_disagree": (lambda: _one(h.fresh_all(h.at(0), media=None, draw=None, tv_power="on", load="off")),
                               [("conflicts", 10), ("is_on", ("tv_a", 10)), ("freshness", 10)]),
    "lamp_e_sources_disagree": (lambda: _one(h.fresh_all(h.at(0), lamp_e="on", switch_f="off")), [("conflicts", 10), ("is_on", ("lamp_e", 10))]),
    "all_stale": (lambda: _one(h.fresh_all(h.at(0), tv_power="on")), [("freshness", 400), ("is_on", ("tv_a", 400)), ("is_on", ("lamp_c", 400))]),
    "unreadable_times": (lambda: _one(_without(h.fresh_all(h.at(0)), "light.lamp_e", "binary_sensor.switch_f_load")
                                      + [h.st("light.lamp_e", "on", None), h.st("binary_sensor.switch_f_load", "on", "2026-11-01T20:00:00")]),
                         [("freshness", 10), ("is_on", ("lamp_e", 10))]),
    "orphan_entity": (lambda: [(h.at(5), h.snap(h.fresh_all(h.at(0)), entities=_entities(**{"light.lamp_e": "dev_missing"})))],
                      [("registry", None), ("freshness", 10), ("is_on", ("lamp_e", 10))]),
    "device_mismatch": (lambda: [(h.at(5), h.snap(h.fresh_all(h.at(0)), entities=_entities(**{"light.lamp_e": "dev_lamp_c"})))],
                        [("registry", None), ("freshness", 10), ("is_on", ("lamp_e", 10))]),
    "playing_vs_stale_off": (lambda: [(h.at(5), h.snap(h.fresh_all(h.at(0), media=None, draw=None, load="off"), sid="s1")),
                                      (h.at(150), h.snap([h.st("media_player.tv_a", "playing", h.at(145))], sid="s2"))],
                             [("conflicts", 150), ("is_on", ("tv_a", 150))]),
    "playing_vs_off_reading": (lambda: _one(h.fresh_all(h.at(0), media="playing", draw=None, load="off")), [("conflicts", 10), ("is_on", ("tv_a", 10))]),
}


def _lines(xs):
    return [[x.kind, x.template, x.text] for x in xs]


def render(sc, question, args) -> list:
    rooms = h.layout()
    if question == "changes":
        room, since, now = args
        a = answers.changes(sc, rooms, room, since=h.at(since), now=h.at(now))
        oracle.changes_ok(a)
        return _lines([a.short, *a.lines])
    if question == "is_on":
        res, now = args
        a = answers.is_on(sc, rooms, res, now=h.at(now))
        oracle.is_on_ok(a)
        return _lines([a.short, *a.lines]) + [["CONFLICTS", c.kind, repr(c.subject)] for c in a.conflicts]
    if question == "freshness":
        out = answers.freshness_lines(sc, now=h.at(args))
    elif question == "conflicts":
        out = answers.conflict_lines(sc, rooms, now=h.at(args))
    elif question == "registry":
        out = answers.registry_lines(sc, rooms)
    else:
        raise ValueError(question)
    oracle.lines_ok(out)
    return _lines(out)
