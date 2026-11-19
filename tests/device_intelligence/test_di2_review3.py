"""DI-2 (offline household awareness): tests added after Bedrock's re-check 3 of PR-B 9102734 (recheck3 sha 5b179449...), written
before the fix they check.  Plan rows HH-21f and HH-21g (pre-registered on PR-A before the fix): a hub assumption is never worded as a
report or reading in a short answer, a change line, a conflict head, a room heading or a note (spec principle 1, section 4.4,
decision D-DI2-4).  Written by GUPPI Lead's builder from the recheck3.md text only; no Bedrock probe file was used.  Synthetic
fixtures only.  One monkeypatch (HH-21g (8), disclosed in its docstring)."""
from __future__ import annotations

import dataclasses
import re
import types

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.kernel import Status

LAMP = "light.lamp_c"
LAMP_T = ("lamp_c", "power")
TV = ("tv_a", "power")
TV_POWER = "binary_sensor.tv_a_power"
ROOM = "living room"
REPORT_WORDS = re.compile(r"\b(report|reports|reported|reading|readings)\b", re.IGNORECASE)
# negations: they say a report does not exist, so they cannot call an assumption one
NEGATIONS = ("no report yet", "no reports yet", "no current reading", "No reported change", "is not a power reading")


def _assumed(state, when):
    return h.st(LAMP, state, when, assumed=True)


def _texts(lines):
    return [(x.kind, x.template, x.text) for x in lines]


def _bare(text: str) -> str:
    for n in NEGATIONS:
        text = text.replace(n, "")
    return text


def _no_report_wording_for_assumptions(lines) -> None:
    """For a scene whose only observations are hub assumptions: no DI-2 line is tagged OBSERVED, and none uses report / reading
    wording (negations excepted).  M1's own lines are out of scope (spec section 7)."""
    for x in lines:
        if not x.template.startswith("HH_"):
            continue
        assert x.kind != "OBSERVED", x
        assert not REPORT_WORDS.search(_bare(x.text)), x


def _no_observed_report_line(lines) -> None:
    """The narrower form: no DI-2 line both carries the OBSERVED tag and uses report or reading wording."""
    for x in lines:
        if x.template.startswith("HH_") and x.kind == "OBSERVED":
            assert not REPORT_WORDS.search(_bare(x.text)), x


def _about(sc, now, target, entity, *, since=h.at(0)):
    """Every DI-2 line about ``target`` (fed only by ``entity``'s hub assumptions): lines whose subject is the target, lines with no
    subject that name the entity, and every line of the target's room answer.  All answers are also checked against the oracle."""
    out = []
    for res in sorted(hh.resources(sc)):
        a = answers.is_on(sc, h.layout(), res, now=now)
        oracle.is_on_ok(a)
        out += [x for x in (a.short, *a.lines) if x.subject == target]
    for room in sorted(set(h.layout().values())):
        a = answers.changes(sc, h.layout(), room, since=since, now=now)
        oracle.changes_ok(a)
        if room == h.layout()[target[0]]:
            out += [a.short, *a.lines]
    rest = [*answers.registry_lines(sc, h.layout()), *answers.freshness_lines(sc, now=now), *answers.conflict_lines(sc, h.layout(), now=now)]
    out += [x for x in rest if x.subject == target or (x.subject is None and f'"{entity}"' in x.text)]
    return out


# --------------------------------------------------------------------------- HH-21f: V13, V16 and the measured control

def _v13(tmp_path, *, assumed=True):
    first = _assumed("on", h.at(8)) if assumed else h.st(LAMP, "on", h.at(8))
    return h.scene(tmp_path, [(h.at(10), h.snap([first])), (h.at(200), h.snap([], sid="s-empty"))])


def test_hh21f_v13_short_answer_for_a_stale_hub_assumption(tmp_path):
    sc = _v13(tmp_path)
    assert hh.point(sc, LAMP_T, h.at(205)).status is Status.STALE
    ans = answers.is_on(sc, h.layout(), "lamp_c", now=h.at(205))
    oracle.is_on_ok(ans)
    assert (ans.short.kind, ans.short.template, ans.short.text) == (
        "ANSWER", "HH_SHORT_STALE_ASSUMED",
        'Not known now. The hub last assumed "on" for "Lamp C" power; it was not measured, and it is too old to describe now.')
    _no_report_wording_for_assumptions([ans.short, *ans.lines])


def test_hh21f_v13_change_line_for_a_stale_hub_assumption(tmp_path):
    sc = _v13(tmp_path)
    ans = answers.changes(sc, h.layout(), ROOM, since=h.at(100), now=h.at(205))
    oracle.changes_ok(ans)
    chg = [x for x in ans.lines if x.template.startswith("HH_CHG_")]
    assert _texts(chg) == [("ESTIMATED", "HH_CHG_STALE_ASSUMED",
                            '"Lamp C" power: the hub\'s last assumption became too old to describe now; it was not measured '
                            '(2026-11-01T20:03:20Z).')]
    assert ans.short.template == "HH_ROOM_HEAD_ASSUMED" and ans.lines[-1].template == "HH_ROOM_CAVEAT_ASSUMED"
    _no_report_wording_for_assumptions([ans.short, *ans.lines])


def test_hh21f_v16_a_change_from_a_hub_assumption_to_a_measured_value(tmp_path):
    sc = h.scene(tmp_path, [(h.at(10), h.snap([_assumed("on", h.at(8))])),
                            (h.at(200), h.snap([h.st(LAMP, "on", h.at(198))], sid="s2"))])
    ans = answers.changes(sc, h.layout(), ROOM, since=h.at(100), now=h.at(205))
    oracle.changes_ok(ans)
    chg = [x for x in ans.lines if x.template.startswith("HH_CHG_")]
    assert _texts(chg) == [("ESTIMATED", "HH_CHG_VALUE_ASSUMED",
                            '"Lamp C" power: the hub assumed "on" (not measured), then "on" was reported (2026-11-01T20:03:20Z).')]
    assert ans.short.template == "HH_ROOM_HEAD_ASSUMED"
    _no_observed_report_line([ans.short, *ans.lines])


def test_hh21f_control_measured_values_keep_the_measured_wording(tmp_path):
    sc = _v13(tmp_path / "a", assumed=False)
    ans = answers.is_on(sc, h.layout(), "lamp_c", now=h.at(205))
    oracle.is_on_ok(ans)
    assert ans.short.template == "HH_SHORT_STALE"
    assert ans.short.text == 'Not known now. The last power report for "Lamp C" said "on", but it is too old to describe now.'
    room = answers.changes(sc, h.layout(), ROOM, since=h.at(100), now=h.at(205))
    oracle.changes_ok(room)
    assert [(x.kind, x.template) for x in room.lines if x.template.startswith("HH_CHG_")] == [("OBSERVED", "HH_CHG_STALE")]
    assert room.short.template == "HH_ROOM_HEAD" and room.lines[-1].template == "HH_ROOM_CAVEAT"
    sc = h.scene(tmp_path / "b", [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8))])),
                                  (h.at(200), h.snap([h.st(LAMP, "off", h.at(198))], sid="s2"))])
    room = answers.changes(sc, h.layout(), ROOM, since=h.at(100), now=h.at(205))
    oracle.changes_ok(room)
    assert _texts([x for x in room.lines if x.template.startswith("HH_CHG_")]) == [
        ("OBSERVED", "HH_CHG_VALUE", '"Lamp C" power: reported "on", then "off" (2026-11-01T20:03:20Z).')]
    sc = h.scene(tmp_path / "c", [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8))])),
                                  (h.at(200), h.snap([h.st(LAMP, "on", h.at(198))], sid="s2"))])
    room = answers.changes(sc, h.layout(), ROOM, since=h.at(100), now=h.at(205))
    assert not [x for x in room.lines if x.template.startswith("HH_CHG_")]          # measured "on" then "on": no change


# --------------------------------------------------------------------------- HH-21g: the wording sweep

def _invalid(tmp_path, *, assumed=True):
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8), assumed=assumed)])),
                              (h.at(30), h.snap([h.st(LAMP, "banana", h.at(28), assumed=assumed)], sid="s2"))])


def test_hh21g_1_an_unreadable_hub_assumption_is_not_called_a_reading(tmp_path):
    sc = _invalid(tmp_path / "a")
    assert hh.point(sc, LAMP_T, h.at(35)).status is Status.INVALID
    ans = answers.changes(sc, h.layout(), ROOM, since=h.at(20), now=h.at(35))
    oracle.changes_ok(ans)
    assert _texts([x for x in ans.lines if x.template.startswith("HH_CHG_")]) == [
        ("ESTIMATED", "HH_CHG_INVALID_ASSUMED",
         '"Lamp C" power: the hub\'s latest assumed value could not be read; it was not measured (2026-11-01T20:00:30Z).')]
    ctl = answers.changes(_invalid(tmp_path / "b", assumed=False), h.layout(), ROOM, since=h.at(20), now=h.at(35))
    assert [(x.kind, x.template) for x in ctl.lines if x.template.startswith("HH_CHG_")] == [("UNKNOWN", "HH_CHG_INVALID")]


def test_hh21g_2_a_dispute_with_a_hub_assumption_names_it_in_the_heads(tmp_path):
    sc = h.scene(tmp_path / "a", [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8))])),
                                  (h.at(14), h.snap([_assumed("off", h.at(12))], sid="s2"))])
    ans = answers.is_on(sc, h.layout(), "lamp_c", now=h.at(20))
    oracle.is_on_ok(ans)
    assert (ans.short.template, ans.short.text) == (
        "HH_SHORT_CONFLICT_ASSUMED", 'Unclear. What GUPPI has about "Lamp C" power, including the hub\'s assumption (not measured), '
                                     'points different ways, and GUPPI does not pick one.')
    heads = [x for x in ans.lines if x.template.startswith("HH_CONF_")]
    assert _texts(heads) == [("CONFLICT", "HH_CONF_SOURCES_ASSUMED",
                              'Conflict about "Lamp C" power: the values GUPPI has, including the hub\'s assumption (not measured), '
                              'differ, and GUPPI does not pick one.')]
    # control (HH-21): Lamp E and Switch F, both measured
    sc = h.scene(tmp_path / "b", [(h.at(10), h.snap(h.fresh_all(h.at(8), lamp_e="on", switch_f="off")))])
    ans = answers.is_on(sc, h.layout(), "lamp_e", now=h.at(20))
    assert ans.short.template == "HH_SHORT_CONFLICT"
    assert [x.template for x in ans.lines if x.template.startswith("HH_CONF_")] == ["HH_CONF_SOURCES"]


def _tv(tmp_path, power: list, *, cast="playing", cast_at=198, man=None):
    sched = [(h.at(10), h.snap(power)), (h.at(cast_at + 2), h.snap([h.st("media_player.tv_a", cast, h.at(cast_at))], sid="s-cast"))]
    return h.scene(tmp_path, sched, man=man or h.manifest_with_assumed("sim." + TV_POWER))


def test_hh21g_3_a_reading_vs_suggestion_conflict_on_a_hub_assumption(tmp_path):
    sc = _tv(tmp_path / "a", [h.st(TV_POWER, "off", h.at(8), assumed=True)])
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(205))
    oracle.is_on_ok(ans)
    assert ans.short.template == "HH_SHORT_CONFLICT_ASSUMED"
    heads = [x for x in ans.lines if x.template.startswith("HH_CONF_")]
    assert _texts(heads) == [("CONFLICT", "HH_CONF_READING_ASSUMED",
                              'Conflict about "TV A" power: the hub\'s assumption (not measured) and a suggestion point different '
                              'ways, and GUPPI does not pick one.')]
    sc = _tv(tmp_path / "b", [h.st(TV_POWER, "off", h.at(8))])                           # control: a stale measured report
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(205))
    assert ans.short.template == "HH_SHORT_CONFLICT"
    assert [x.template for x in ans.lines if x.template.startswith("HH_CONF_")] == ["HH_CONF_READING"]


def test_hh21g_4_a_disputed_point_side_with_a_hub_assumption_is_not_observed(tmp_path):
    sched = [(h.at(10), h.snap([h.st(TV_POWER, "on", h.at(8))])),
             (h.at(12), h.snap([h.st(TV_POWER, "off", h.at(9), assumed=True)], sid="s-assumed")),
             (h.at(14), h.snap([h.st("media_player.tv_a", "paused", h.at(13))], sid="s-cast"))]
    sc = h.scene(tmp_path / "b", sched, man=h.manifest_with_assumed("sim." + TV_POWER))
    assert hh.point(sc, TV, h.at(20)).status is Status.DISPUTED
    reading = [c for c in hh.conflicts(sc, h.layout(), now=h.at(20)) if c.kind == "READING_VS_SUGGESTION" and c.subject == TV]
    assert [(s.status, s.value, s.basis) for s in reading[0].observed] == [(Status.DISPUTED, None, "ASSUMED")]
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    side = [x for x in ans.lines if x.template.startswith("HH_SIDE_POINT_DISPUTED")]
    assert _texts(side) == [("ESTIMATED", "HH_SIDE_POINT_DISPUTED_ASSUMED",
                             'The sources for "TV A" power, including the hub\'s assumption (not measured), disagree.')]
    # control: TV A power measured "on" and Plug B load measured "off" (both feed TV A power), Cast paused
    sched = [(h.at(10), h.snap([h.st(TV_POWER, "on", h.at(8)), h.st("binary_sensor.plug_b_load", "off", h.at(8))])),
             (h.at(14), h.snap([h.st("media_player.tv_a", "paused", h.at(13))], sid="s-cast"))]
    sc = h.scene(tmp_path / "c", sched)
    assert hh.point(sc, TV, h.at(20)).status is Status.DISPUTED
    reading = [c for c in hh.conflicts(sc, h.layout(), now=h.at(20)) if c.kind == "READING_VS_SUGGESTION" and c.subject == TV]
    assert [(s.status, s.value, s.basis) for s in reading[0].observed] == [(Status.DISPUTED, None, "MEASURED")]
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(20))
    oracle.is_on_ok(ans)
    assert [(x.kind, x.template) for x in ans.lines if x.template.startswith("HH_SIDE_POINT_DISPUTED")] == \
        [("OBSERVED", "HH_SIDE_POINT_DISPUTED")]


def _superseded(tmp_path, *, assumed=True):
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8), assumed=assumed)])),
                              (h.at(12), h.snap([h.st(LAMP, "on", h.at(4), assumed=assumed)], sid="s-late"))])


def test_hh21g_5_a_superseded_hub_assumption_was_replaced_by_a_newer_assumption(tmp_path):
    sc = _superseded(tmp_path / "a")
    src = hh.staleness(sc, now=h.at(205)).sources["sim.light.lamp_c#assumed"]
    assert src.verdict == "SUPERSEDED"
    mine = [x for x in answers.freshness_lines(sc, now=h.at(205)) if x.template.startswith("HH_FRESH_SOURCE")]
    assert [x.text for x in mine if '"light.lamp_c"' in x.text] == [
        '"light.lamp_c", the hub\'s assumed state (not measured): replaced by a newer assumption (last assumption 3 min ago, '
        '2026-11-01T20:00:04Z).']
    sc = _superseded(tmp_path / "b", assumed=False)                                    # control
    assert [x.text for x in answers.freshness_lines(sc, now=h.at(205)) if x.template == "HH_FRESH_SOURCE" and "lamp_c" in x.text] \
        == ['"light.lamp_c": replaced by a newer report (last report 3 min ago, 2026-11-01T20:00:04Z).']


def _held(tmp_path, *, assumed=True):
    ents = [{"entity_id": e, "device_id": ("dev_missing" if e == LAMP else d), "platform": "x"} for e, d in h.ENTITY_DEVICE.items()]
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8), assumed=assumed)])),
                              (h.at(14), h.snap([], sid="s2", entities=ents))])


def test_hh21g_6_an_assumption_held_after_a_set_aside_is_not_called_a_report(tmp_path):
    sc = _held(tmp_path / "a")
    held = [x for x in answers.freshness_lines(sc, now=h.at(20)) if x.template.startswith("HH_FRESH_HELD")]
    assert _texts(held) == [("NOTE", "HH_FRESH_HELD_ASSUMED",
                             'Note: an earlier hub assumption for "light.lamp_c" (not measured), received before it was set aside, '
                             'still counts in the kernel\'s answer.')]
    sc = _held(tmp_path / "b", assumed=False)                                          # control
    assert [x.template for x in answers.freshness_lines(sc, now=h.at(20)) if x.template.startswith("HH_FRESH_HELD")] == ["HH_FRESH_HELD"]


def _repeated(tmp_path, *, assumed=True, entities=None):
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st(LAMP, "on", h.at(8), assumed=assumed)], entities=entities)),
                              (h.at(14), h.snap([h.st(LAMP, "on", h.at(8), assumed=assumed)], sid="s2", entities=entities))])


def test_hh21g_7_a_re_sent_hub_assumption_is_not_called_a_report(tmp_path):
    want = "re-sent the hub's assumed state with an unchanged time"
    sc = _repeated(tmp_path / "a")
    fresh = [x.text for x in answers.freshness_lines(sc, now=h.at(20)) if x.template == "HH_FRESH_FLAG"]
    assert fresh == [f'Note: "light.lamp_c" {want}.']
    room = answers.changes(sc, h.layout(), ROOM, since=h.at(11), now=h.at(20))
    oracle.changes_ok(room)
    assert [x.text for x in room.lines if x.template == "HH_ROOM_FLAG"] == [f'Note: "light.lamp_c" {want} (2026-11-01T20:00:14Z).']
    sc = _repeated(tmp_path / "b", assumed=False)                                      # control: measured
    assert [x.text for x in answers.freshness_lines(sc, now=h.at(20)) if x.template == "HH_FRESH_FLAG"] == \
        ['Note: "light.lamp_c" re-sent a report with an unchanged time.']
    # an entry that never reached the kernel (set aside in both steps): its basis is not shown, so neither word is used
    ents = [{"entity_id": e, "device_id": ("dev_missing" if e == LAMP else d), "platform": "x"} for e, d in h.ENTITY_DEVICE.items()]
    sc = _repeated(tmp_path / "c", assumed=False, entities=ents)
    room = answers.changes(sc, h.layout(), ROOM, since=h.at(11), now=h.at(20))
    assert [x.text for x in room.lines if x.template == "HH_ROOM_FLAG"] == \
        ['Note: "light.lamp_c" re-sent its state with an unchanged time (2026-11-01T20:00:14Z).']


def test_hh21g_8_a_hub_assumption_that_becomes_unknown_is_not_called_a_reading(tmp_path, monkeypatch):
    """MONKEYPATCH (disclosed): no synthetic scene takes a projection from ESTIMATED to UNKNOWN (the kernel keeps an expired claim
    as STALE), so this wraps ``timeline.timeline`` for the renderer only: the last step's Lamp C power point is replaced by an
    UNKNOWN point and a BECAME_UNKNOWN change is added.  The before point (a real ESTIMATED projection) is untouched."""
    sc = h.scene(tmp_path, [(h.at(10), h.snap([_assumed("on", h.at(8))])), (h.at(30), h.snap([], sid="s2"))])
    real = answers.tl.timeline

    def fake(kernel, steps, targets, roots):
        t = real(kernel, steps, targets, roots)
        pts = dict(t.points)
        if LAMP_T in pts and len(pts[LAMP_T]) == 2:
            p0, p1 = pts[LAMP_T]
            assert p0.status is Status.ESTIMATED
            pts[LAMP_T] = (p0, dataclasses.replace(p1, status=Status.UNKNOWN, estimate=None, last_observed=None, supporting=(),
                                                   conflicting=(), excluded=(), observed_window=None))
            change = answers.tl.Change(steps[1].index, LAMP_T, "BECAME_UNKNOWN", (Status.ESTIMATED, "on"), (Status.UNKNOWN, None), ())
            return types.SimpleNamespace(points=pts, changes=(*(c for c in t.changes if c.target != LAMP_T), change), flags=t.flags)
        return t

    monkeypatch.setattr(answers.tl, "timeline", fake)
    ans = answers.changes(sc, h.layout(), ROOM, since=h.at(20), now=h.at(35))
    oracle.changes_ok(ans)
    assert _texts([x for x in ans.lines if x.template.startswith("HH_CHG_")]) == [
        ("ESTIMATED", "HH_CHG_UNKNOWN_ASSUMED",
         '"Lamp C" power: the hub\'s assumption no longer counts, and nothing current replaces it (2026-11-01T20:00:30Z); '
         'this is not the same as off.')]


def test_hh21g_9_property_no_line_calls_a_hub_assumption_a_report(tmp_path):
    """For scenes whose only observations are hub assumptions (V13, (1), (5), (6), (7), and a fresh assumption), every DI-2 line
    about Lamp C power, across every DI-2 answer and line list."""
    scenes = [(_v13(tmp_path / "v13"), h.at(205)), (_invalid(tmp_path / "inv"), h.at(35)), (_superseded(tmp_path / "sup"), h.at(205)),
              (_superseded(tmp_path / "sup2"), h.at(20)), (_held(tmp_path / "held"), h.at(20)), (_repeated(tmp_path / "rep"), h.at(20)),
              (h.scene(tmp_path / "fresh", [(h.at(10), h.snap([_assumed("on", h.at(8))]))]), h.at(20))]
    for sc, now in scenes:
        lines = _about(sc, now, LAMP_T, LAMP)
        assert any(x.kind == "ESTIMATED" for x in lines)
        _no_report_wording_for_assumptions(lines)
        _no_observed_report_line(lines)


def test_basis_fails_closed_to_assumed():
    """Should-fix (recheck3, the '_basis fails open' hand mutant): only the kernel's 'measured' is MEASURED."""
    for recorded, want in ((None, "ASSUMED"), ("estimated", "ASSUMED"), ("", "ASSUMED"), ("MEASURED", "ASSUMED"),
                           ("measured", "MEASURED")):
        assert hh._basis(types.SimpleNamespace(basis=recorded)) == want, recorded
