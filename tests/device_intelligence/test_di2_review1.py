"""DI-2 (offline household awareness): tests added after Bedrock's red-team of PR-B 02d15ae (critique sha cd08dd96...), written
before the fixes they check.  Not pre-code cases: plan rows HH-3b, HH-16b, HH-21b, HH-21c, HH-21d, HH-34 (amended by decision D-DI2-1),
HH-36b and HH-36c, plus the named mutation survivors.  Synthetic fixtures only.  Two tests use monkeypatches (stated in each)."""
from __future__ import annotations

import json
import re

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.kernel import Status

LAMP_C = ("lamp_c", "power")


def _cmd(target: str, when: str) -> dict:
    return {"type": "call_service", "domain": "light", "service": "SERVICE_A", "target": target, "at": when}


def _assumed_after_measured(tmp_path, *, command: bool):
    """HH-21b: Lamp C measured "off" (within TTL); optionally a command; then the hub's assumed_state "on" while the measured report
    is still within its TTL."""
    ev = [_cmd("light.lamp_c", h.at(30).isoformat())] if command else []
    return h.scene(tmp_path, [(h.at(10), h.snap([h.st("light.lamp_c", "off", h.at(8))])),
                              (h.at(40), h.snap([h.st("light.lamp_c", "on", h.at(38), assumed=True)], sid="s2", events=ev))])


def _no_observed_assumed_on(lines) -> None:
    """Nothing tagged OBSERVED carries the assumed value "on" for Lamp C, and nothing words it as a report."""
    for x in lines:
        if x.kind == "OBSERVED" and '"Lamp C"' in x.text:
            assert '"on"' not in x.text, x
        assert not re.search(r'reported "on" for "Lamp C"', x.text), x


# --------------------------------------------------------------------------- B-BL1 / HH-21b: an #assumed side is never observed

def test_hh21b_assumed_side_after_a_command_is_estimated_never_observed(tmp_path):
    for command in (True, False):
        sc = _assumed_after_measured(tmp_path / str(command), command=command)
        confs = [c for c in hh.conflicts(sc, h.layout(), now=h.at(50)) if c.subject == LAMP_C]
        assert [c.kind for c in confs] == ["SOURCES_DISAGREE"]
        sides = sorted((s.source_id, s.basis, s.value) for s in confs[0].observed)
        assert sides == [("sim.light.lamp_c", "MEASURED", False), ("sim.light.lamp_c#assumed", "ASSUMED", True)], sides
        ans = answers.is_on(sc, h.layout(), "lamp_c", now=h.at(50))
        oracle.is_on_ok(ans)
        # amended after Bedrock re-check 3 (plan HH-21g (2), pre-registered before that fix): one side is the hub's assumption
        assert ans.short.template == "HH_SHORT_CONFLICT_ASSUMED"
        side_lines = [x for x in ans.lines if x.template.startswith("HH_SIDE")]
        assert [(x.template, x.kind) for x in side_lines] == [("HH_SIDE_REPORT", "OBSERVED"), ("HH_SIDE_ASSUMED", "ESTIMATED")]
        assert side_lines[0].text == 'Observed: "light.lamp_c" reported "off" for "Lamp C" power (42 s ago, 2026-11-01T20:00:08Z).'
        assert side_lines[1].text == ('Assumed, not measured: the hub assumes "on" for "Lamp C" power through "light.lamp_c" '
                                      '(12 s ago, 2026-11-01T20:00:38Z).')
        _no_observed_assumed_on([ans.short, *ans.lines])
        fresh = [x for x in ans.lines if x.kind == "FRESHNESS"]
        assert len({x.text for x in fresh}) == len(fresh), [x.text for x in fresh]
        assert [x.template for x in fresh if x.template.startswith("HH_FRESH_SOURCE")] == ["HH_FRESH_SOURCE", "HH_FRESH_SOURCE_ASSUMED"]
        ch = answers.changes(sc, h.layout(), "living room", since=h.at(20), now=h.at(50))
        oracle.changes_ok(ch)
        _no_observed_assumed_on([ch.short, *ch.lines])
        assert ("HH_ROOM_COMMAND" in [x.template for x in ch.lines]) is command


def test_hh21b_freshness_lines_are_never_identical_for_a_measured_and_an_assumed_route(tmp_path):
    """Both routes of Lamp C carry the same report time (two snapshots), so verdict, age and time coincide: the two freshness lines
    must still differ."""
    sc = h.scene(tmp_path, [(h.at(10), h.snap([h.st("light.lamp_c", "off", h.at(8))])),
                            (h.at(12), h.snap([h.st("light.lamp_c", "on", h.at(8), assumed=True)], sid="s2"))])
    lines = answers.freshness_lines(sc, now=h.at(20))
    oracle.lines_ok(lines)
    texts = [x.text for x in lines]
    assert len(set(texts)) == len(texts), texts
    assert any(x.template == "HH_FRESH_SOURCE_ASSUMED" and "assumed state (not measured)" in x.text for x in lines), texts


def test_hh21b_sources_disagree_lists_every_side_the_kernel_did_not_exclude_and_no_excluded_one(tmp_path):
    """O123: an older Lamp E report is superseded (excluded) while two newer reports dispute; the conflict lists exactly the two
    non-excluded observations, each with its basis."""
    sched = [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_e="on", switch_f="on"), sid="s1")),
             (h.at(65), h.snap(h.fresh_all(h.at(60), lamp_e="on", switch_f="off"), sid="s2"))]
    sc = h.scene(tmp_path, sched)
    p = hh.point(sc, ("lamp_e", "power"), h.at(70))
    assert p.status is Status.DISPUTED
    details = hh.tl.observation_details(sc.kernel, p)
    assert any(d.placement == "excluded" for d in details)
    want = sorted(d.obs_id for d in details if d.placement != "excluded")
    conf = [c for c in hh.conflicts(sc, h.layout(), now=h.at(70)) if c.subject == ("lamp_e", "power")]
    assert len(conf) == 1
    got = sorted((s.source_id, s.observed_at) for s in conf[0].observed)
    assert got == sorted((d.source_id, d.observed_at) for d in details if d.obs_id in want)
    assert {s.basis for s in conf[0].observed} == {"MEASURED"}


# --------------------------------------------------------------------------- B-BL2 / HH-36b: measured, stale, then assumed

def test_hh36b_measured_then_stale_then_assumed_is_an_assumption_never_a_returned_reading(tmp_path):
    sc = h.scene(tmp_path, [(h.at(10), h.snap([h.st("light.lamp_c", "on", h.at(8))])),
                            (h.at(200), h.snap([h.st("light.lamp_e", "on", h.at(198))], sid="s2")),
                            (h.at(300), h.snap([h.st("light.lamp_c", "on", h.at(298), assumed=True)], sid="s3"))])
    ans = answers.changes(sc, h.layout(), "living room", since=h.at(100), now=h.at(310))
    oracle.changes_ok(ans)
    lamp = [x for x in ans.lines if x.subject == LAMP_C]
    assert [(x.template, x.kind) for x in lamp] == [("HH_CHG_STALE", "OBSERVED"), ("HH_CHG_ASSUMED", "ESTIMATED")]
    assert lamp[1].text == '"Lamp C" power: the hub now assumes "on"; not measured (2026-11-01T20:05:00Z).'
    assert not any("a current reading returned" in x.text for x in ans.lines)
    _no_observed_assumed_on(ans.lines)


# --------------------------------------------------------------------------- B-S5 / HH-36c: room scoping; O375 set-aside parse

def test_hh36c_bedroom_commands_and_set_aside_notes_never_appear_in_the_living_room(tmp_path):
    ents = [{"entity_id": e, "device_id": ("dev_missing" if e == "light.lamp_e" else d), "platform": "x"}
            for e, d in h.ENTITY_DEVICE.items()]
    ev = [_cmd("light.lamp_e", h.at(60).isoformat())]
    sched = [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")),
             (h.at(65), h.snap(h.fresh_all(h.at(0)), sid="s2", entities=ents, events=ev))]
    sc = h.scene(tmp_path, sched)
    bed = answers.changes(sc, h.layout(), "bedroom", since=h.at(30), now=h.at(70))
    oracle.changes_ok(bed)
    assert "HH_ROOM_COMMAND" in [x.template for x in bed.lines]
    assert "HH_ROOM_ASIDE" in [x.template for x in bed.lines]
    living = answers.changes(sc, h.layout(), "living room", since=h.at(30), now=h.at(70))
    oracle.changes_ok(living)
    assert not any("light.lamp_e" in x.text for x in [living.short, *living.lines]), [x.text for x in living.lines]
    assert not any(x.template in ("HH_ROOM_COMMAND", "HH_ROOM_ASIDE") for x in living.lines)


def test_a_quarantined_living_room_entity_in_the_window_is_noted_once_with_its_reason(tmp_path):
    """O375: the set-aside code is the first reason after 'QUARANTINED:'; repeated in two steps, it is noted once."""
    ents = [{"entity_id": e, "device_id": ("dev_missing" if e == "light.lamp_c" else d), "platform": "x"}
            for e, d in h.ENTITY_DEVICE.items()]
    sched = [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")),
             (h.at(50), h.snap(h.fresh_all(h.at(0)), sid="s2", entities=ents)),
             (h.at(60), h.snap(h.fresh_all(h.at(0)), sid="s3", entities=ents))]
    sc = h.scene(tmp_path, sched)
    ans = answers.changes(sc, h.layout(), "living room", since=h.at(30), now=h.at(70))
    oracle.changes_ok(ans)
    aside = [x for x in ans.lines if x.template == "HH_ROOM_ASIDE"]
    assert len(aside) == 1 and '"light.lamp_c"' in aside[0].text, [x.text for x in ans.lines]
    assert dict(aside[0].slots)["why"] == answers._WHY["ORPHAN"]


def test_a_command_with_a_naive_time_is_shown_with_time_unknown(tmp_path):
    """O195 (B-S7): a naive command time never renders through the box-local zone."""
    ev = [_cmd("light.lamp_c", "2026-11-01T20:00:58")]
    sched = [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")), (h.at(65), h.snap(h.fresh_all(h.at(0)), sid="s2", events=ev))]
    sc = h.scene(tmp_path, sched)
    ans = answers.changes(sc, h.layout(), "living room", since=h.at(30), now=h.at(70))
    oracle.changes_ok(ans)
    cmd = [x for x in ans.lines if x.template == "HH_ROOM_COMMAND"]
    assert [x.text for x in cmd] == ['A command was recorded for "light.lamp_c" (time unknown); a command is not evidence of its result.']


# --------------------------------------------------------------------------- B-S6: complete conflict lists (O137)

def test_a_cross_check_with_both_assumptions_yields_both_conflicts(tmp_path, monkeypatch):
    """MONKEYPATCH (disclosed): M1 today gives each cross-check one assumption, so this wraps household's imported M1 explain to add
    an INFERENCE_DISAGREES_WITH_KNOWN assumption to the HH-20 cross-check.  Contract (spec 4.3 Completeness): both conflicts."""
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media="playing", draw="0", load=None)))])
    real = hh.m1_explain

    def wrapped(scene, resource, **kw):
        e = real(scene, resource, **kw)
        infs = tuple(i if i.rule_id != "R-CROSSCHECK" else type(i)(*[(*i.assumptions, "INFERENCE_DISAGREES_WITH_KNOWN")
                                                                       if f == "assumptions" else getattr(i, f)
                                                                       for f in i.__dataclass_fields__])
                     for i in e.inferences)
        return type(e)(*[infs if f == "inferences" else getattr(e, f) for f in e.__dataclass_fields__])

    base = [c.kind for c in hh.conflicts(sc, h.layout(), now=h.at(10)) if c.subject == ("tv_a", "power")]
    assert base == ["SUGGESTIONS_DISAGREE"]
    monkeypatch.setattr(hh, "m1_explain", wrapped)
    kinds = sorted(c.kind for c in hh.conflicts(sc, h.layout(), now=h.at(10)) if c.subject == ("tv_a", "power"))
    assert kinds == ["READING_VS_SUGGESTION", "SUGGESTIONS_DISAGREE"]


# --------------------------------------------------------------------------- B-S4 / HH-21c: a missing value is never a value (O251, O253)

def _render(sc, side):
    c = hh.Conflict("SOURCES_DISAGREE", LAMP_C, (side,), ())
    return answers._side_lines(sc, c, h.at(50))


def test_hh21c_a_side_whose_value_could_not_be_typed_is_unreadable_never_none(tmp_path):
    sc = h.scene(tmp_path, [(h.at(10), h.snap([h.st("light.lamp_c", "off", h.at(8))]))])
    cases = {
        "report": hh.ObservedSide(LAMP_C, "light.lamp_c", "sim.light.lamp_c", None, None, h.at(8), "MEASURED"),
        "assumed": hh.ObservedSide(LAMP_C, "light.lamp_c", "sim.light.lamp_c#assumed", None, None, h.at(8), "ASSUMED"),
        "unknown point": hh.ObservedSide(LAMP_C, None, None, Status.UNKNOWN, None, None, "MEASURED"),
        "disputed point": hh.ObservedSide(LAMP_C, None, None, Status.DISPUTED, None, None, "MEASURED"),
        "assumed point": hh.ObservedSide(LAMP_C, None, None, Status.ESTIMATED, True, h.at(8), "ASSUMED"),
        "known point": hh.ObservedSide(LAMP_C, None, None, Status.KNOWN, False, h.at(8), "MEASURED"),
    }
    want = {"report": ("HH_SIDE_UNREADABLE", "UNKNOWN"), "assumed": ("HH_SIDE_UNREADABLE", "UNKNOWN"),
            "unknown point": ("HH_SIDE_POINT_NONE", "UNKNOWN"), "disputed point": ("HH_SIDE_POINT_DISPUTED", "OBSERVED"),
            "assumed point": ("HH_SIDE_POINT_ASSUMED", "ESTIMATED"), "known point": ("HH_SIDE_POINT", "OBSERVED")}
    for name, side in cases.items():
        out = _render(sc, side)
        assert [(x.template, x.kind) for x in out] == [want[name]], (name, out)
        oracle.line_ok(out[0])
        assert "None" not in out[0].text, (name, out[0].text)
    assert _render(sc, cases["report"])[0].text == ('"light.lamp_c" sent a value for "Lamp C" power that could not be read '
                                                     '(42 s ago, 2026-11-01T20:00:08Z).')


def test_hh21c_a_disputed_point_side_says_the_sources_disagree_even_with_a_value(tmp_path):
    sc = h.scene(tmp_path, [(h.at(10), h.snap([h.st("light.lamp_c", "off", h.at(8))]))])
    out = _render(sc, hh.ObservedSide(LAMP_C, None, None, Status.DISPUTED, True, h.at(8), "MEASURED"))
    assert [x.template for x in out] == ["HH_SIDE_POINT_DISPUTED"]


# --------------------------------------------------------------------------- B-S2 / HH-16b: clock-ahead reason surfaced in both places

def test_hh16b_a_clock_ahead_report_names_the_kernel_reason_and_the_receipt_time(tmp_path):
    states = h.fresh_all(h.at(0), lamp_e=None) + [h.st("light.lamp_e", "on", h.at(605))]
    sc = h.scene(tmp_path, [(h.at(5), h.snap(states))])
    s = hh.staleness(sc, now=h.at(10)).sources["sim.light.lamp_e"]
    assert s.verdict == "UNREADABLE" and s.observed_at is None
    ans = answers.is_on(sc, h.layout(), "lamp_e", now=h.at(10))
    oracle.is_on_ok(ans)
    tids = [x.template for x in ans.lines]
    assert "NOTE_CLOCK" in tids                                            # M1's note (kernel reason TIMESTAMP_AHEAD_OF_RECEIPT)
    mine = [x for x in ans.lines if x.kind == "FRESHNESS" and '"light.lamp_e":' in x.text]
    assert [x.template for x in mine] == ["HH_FRESH_SOURCE_CLOCK"], [x.text for x in mine]
    assert mine[0].text == ('"light.lamp_e": not used: latest invalid; its clock looks wrong, so its time was treated as the receipt '
                            'time (2026-11-01T20:00:05Z).')
    assert not any("unreadable" in x.text and "time unknown" in x.text for x in mine)


# --------------------------------------------------------------------------- A-S2 / B-S3 / HH-3b: the HINT form

def test_hh3b_a_hint_has_the_spec_grouping_form_and_the_inference_is_tagged_inferred(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0))))])
    tv = hh.registry(sc, h.layout()).devices["dev_tv_a"]
    assert len(tv.hints) == 1
    hint = tv.hints[0]
    assert (hint.record_id, hint.link) == ("flow:flow_r1", "SAME_ROOT_ONLY")
    assert hint.grouping == hh.Grouping("HINT", "SHARES_IDENTIFIER_WITH_DISCOVERED")
    assert all(e.grouping.level == "STRONG" for e in tv.entities)
    lines = answers.registry_lines(sc, h.layout())
    oracle.lines_ok(lines)
    reg = [x for x in lines if x.template == "HH_REG_HINT"]
    inf = [x for x in lines if x.template == "HH_REG_HINT_INFERRED"]
    assert len(reg) == 1 and reg[0].kind == "REGISTRY"
    assert not re.search(r"probably|same device", reg[0].text)
    assert len(inf) == 1 and inf[0].kind == "INFERRED"
    assert all(w in inf[0].text for w in ("probably", "same device", "not confirmed", "not grouped"))
    assert [x.template for x in lines].index("HH_REG_HINT_INFERRED") == [x.template for x in lines].index("HH_REG_HINT") + 1
    for x in lines:
        if "same device" in x.text:
            assert x.kind == "INFERRED", x


# --------------------------------------------------------------------------- A-S1 / B-S1 / HH-34 (D-DI2-1): refused quiet window

def test_hh34_d_di2_1_a_quiet_window_with_a_refused_snapshot_is_not_known_never_no_change(tmp_path):
    first, second = h.snap(h.fresh_all(h.at(0)), sid="s1"), h.snap(h.fresh_all(h.at(60)), sid="s2")
    bad = json.loads(h.snap(h.fresh_all(h.at(62)), sid="s3"))
    bad["synthetic"] = False
    sc = h.scene(tmp_path, [(h.at(5), first), (h.at(65), second), (h.at(68), json.dumps(bad).encode())])
    ans = answers.changes(sc, h.layout(), "living room", since=h.at(30), now=h.at(70))
    oracle.changes_ok(ans)
    assert ans.short.template == "HH_ROOM_UNSURE"
    assert ans.short.text == ('Not known whether anything changed in "living room" after 2026-11-01T20:00:30Z up to '
                              '2026-11-01T20:01:10Z: a snapshot in this window was refused.')
    assert not ans.short.text.startswith("No reported change")
    assert [x.template for x in ans.lines] == ["HH_ROOM_REFUSED", "HH_ROOM_CAVEAT"]
    quiet = answers.changes(sc, h.layout(), "living room", since=h.at(30), now=h.at(66))
    oracle.changes_ok(quiet)
    assert quiet.short.template == "HH_ROOM_NONE"
    changed = h.scene(tmp_path / "c", [(h.at(5), first), (h.at(65), h.snap(h.fresh_all(h.at(60), lamp_c="off"), sid="s2")),
                                       (h.at(68), json.dumps(bad).encode())])
    both = answers.changes(changed, h.layout(), "living room", since=h.at(30), now=h.at(70))
    oracle.changes_ok(both)
    assert both.short.template == "HH_ROOM_HEAD" and "HH_ROOM_REFUSED" in [x.template for x in both.lines]


# --------------------------------------------------------------------------- post-code (after mutation run 5): basis values pinned

def test_the_assumed_route_and_an_estimated_point_carry_basis_assumed(tmp_path):
    """Post-code (run 5 survivors O094, O128): the basis value itself is ASSUMED, not merely 'not MEASURED'."""
    import dataclasses
    import types
    sc = _assumed_after_measured(tmp_path, command=False)
    src = hh.staleness(sc, now=h.at(50)).sources
    assert (src["sim.light.lamp_c"].basis, src["sim.light.lamp_c#assumed"].basis) == ("MEASURED", "ASSUMED")
    est = types.SimpleNamespace(status=Status.ESTIMATED, estimate=True, observed_window=(h.at(8), h.at(8)), last_observed=None)
    known = types.SimpleNamespace(status=Status.KNOWN, estimate=False, observed_window=(h.at(8), h.at(8)), last_observed=None)
    assert hh._side_of_point(est, LAMP_C).basis == "ASSUMED"
    assert hh._side_of_point(known, LAMP_C).basis == "MEASURED"
    hint = hh.Hint("flow:x", "SAME_ROOT_ONLY", hh.HINT_GROUPING)
    try:
        hint.link = "CORROBORATED"
    except dataclasses.FrozenInstanceError:
        pass
    else:
        raise AssertionError("Hint must be frozen")


def test_a_set_aside_entity_with_two_current_routes_gets_one_aside_line_and_one_held_note(tmp_path):
    """Post-code (run 5 survivors O257, O259): set-aside and 'still counts' lines are per entity, never one per route."""
    ents = [{"entity_id": e, "device_id": ("dev_missing" if e == "light.lamp_c" else d), "platform": "x"}
            for e, d in h.ENTITY_DEVICE.items()]
    sc = h.scene(tmp_path, [(h.at(10), h.snap([h.st("light.lamp_c", "on", h.at(8))])),
                            (h.at(12), h.snap([h.st("light.lamp_c", "on", h.at(9), assumed=True)], sid="s2")),
                            (h.at(14), h.snap([], sid="s3", entities=ents))])
    src = hh.staleness(sc, now=h.at(20)).sources
    assert [(src[k].verdict, src[k].kernel_verdict) for k in ("sim.light.lamp_c", "sim.light.lamp_c#assumed")] == \
        [("SET_ASIDE", "CURRENT"), ("SET_ASIDE", "CURRENT")]
    lines = answers.freshness_lines(sc, now=h.at(20))
    oracle.lines_ok(lines)
    mine = [x.template for x in lines if '"light.lamp_c"' in x.text]
    assert mine.count("HH_FRESH_SOURCE_ASIDE") == 1 and mine.count("HH_FRESH_HELD") == 1, mine
    assert len({x.text for x in lines}) == len(lines)


def test_an_excluded_assumed_route_is_labelled_as_the_hubs_assumption(tmp_path, monkeypatch):
    """Post-code (run 5 survivor O268).  MONKEYPATCH (disclosed): no synthetic scene reached an EXCLUDED verdict with another kernel
    reason for the #assumed route, so this replaces household.staleness for the renderer only."""
    import dataclasses
    from guppi.kernel import Reason
    sc = _assumed_after_measured(tmp_path, command=False)
    real = hh.staleness(sc, now=h.at(50))
    s = real.sources["sim.light.lamp_c#assumed"]
    fake = dataclasses.replace(real, sources={**real.sources, s.source_id: dataclasses.replace(
        s, verdict="EXCLUDED", kernel_verdict="EXCLUDED", reason=Reason.MAPPING_REVOKED)})
    monkeypatch.setattr(answers.hh, "staleness", lambda scene, now: fake)
    lines = answers.freshness_lines(sc, now=h.at(50))
    oracle.lines_ok(lines)
    mine = [x for x in lines if x.template.startswith("HH_FRESH_SOURCE_EXCLUDED")]
    assert [x.template for x in mine] == ["HH_FRESH_SOURCE_EXCLUDED_ASSUMED"]
    assert "the hub's assumed state (not measured): not used:" in mine[0].text


# --------------------------------------------------------------------------- HH-21d: the device freshness line never calls an assumption a report
# Written before the fix (red first). An assumption must never be called a "newest report".


def _lamp_c_device_line(lines):
    """The one per-device freshness line for Lamp C (HH_FRESH_DEVICE or HH_FRESH_DEVICE_ASSUMED)."""
    mine = [x for x in lines if x.template.startswith("HH_FRESH_DEVICE") and '"Lamp C"' in x.text]
    assert len(mine) == 1, [x.text for x in lines if "Lamp C" in x.text or x.template.startswith("HH_FRESH_DEVICE")]
    return mine[0]


def _lamp_c_freshness(sc, now):
    dev = hh.staleness(sc, now=now).devices["dev_lamp_c"]
    lines = answers.freshness_lines(sc, now=now)
    oracle.lines_ok(lines)
    return dev, _lamp_c_device_line(lines)


def test_hh21d_when_the_newest_item_is_an_assumption_the_device_line_is_estimated_never_newest_report(tmp_path):
    """HH-21d setups (1), (2) and (4): the newest item is a hub assumption, so the device line must not say "newest report"."""
    cases = {
        "assumption_newer": _assumed_after_measured(tmp_path / "newer", command=False),  # (1) HH-21b
        "only_assumption": h.scene(tmp_path / "only", [(h.at(10), h.snap([h.st("light.lamp_c", "on", h.at(8), assumed=True)]))]),  # (2)
        "same_time": h.scene(tmp_path / "same", [(h.at(10), h.snap([h.st("light.lamp_c", "off", h.at(8))])),  # (4)
                                                (h.at(12), h.snap([h.st("light.lamp_c", "on", h.at(8), assumed=True)], sid="s2"))]),
    }
    nows = {"assumption_newer": h.at(50), "only_assumption": h.at(20), "same_time": h.at(20)}
    for name, sc in cases.items():
        dev, line = _lamp_c_freshness(sc, nows[name])
        assert "newest report" not in line.text, (name, line)
        assert "newest item is the hub's assumption" in line.text, (name, line)
        assert line.kind == "ESTIMATED", (name, line)
        assert line.template == "HH_FRESH_DEVICE_ASSUMED", (name, line)
        assert getattr(dev, "newest_basis", None) == "ASSUMED", (name, dev)


def test_hh21d_when_the_newest_item_is_a_measured_report_the_device_line_says_newest_report(tmp_path):
    """HH-21d setup (3): an earlier assumption, then a later measured report; the device line may say "newest report"."""
    sc = h.scene(tmp_path, [(h.at(10), h.snap([h.st("light.lamp_c", "off", h.at(8), assumed=True)])),
                            (h.at(40), h.snap([h.st("light.lamp_c", "on", h.at(38))], sid="s2"))])
    dev, line = _lamp_c_freshness(sc, h.at(50))
    assert line.template == "HH_FRESH_DEVICE" and line.kind == "FRESHNESS", line
    assert "newest report" in line.text and "hub's assumption" not in line.text, line
    assert getattr(dev, "newest_basis", None) == "MEASURED", dev
    assert line.text == '"Lamp C": 0 of 1 reporting entities current; newest report 12 s ago (2026-11-01T20:00:38Z).'
