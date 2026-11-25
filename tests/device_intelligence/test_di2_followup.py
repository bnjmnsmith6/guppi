"""DI-2 (offline household awareness): follow-up tests after #36 / #38 (Bedrock delta check 6 and hidden set C should-fix items).

Written by GUPPI Lead's builder from the repo and the two Bedrock outcome files only (delta6.md SF1, di2-hidden-c-results.md S1-S3);
no Bedrock probe, case or harness file was opened or copied.  Synthetic only, offline.  No production code is changed by this file.

* The spec names templates that exist and quotes them verbatim (hidden set C S1, S2; plus the same drift found by this scan:
  ``SHORT_SUGGESTED_PROBABLY`` / ``SHORT_SUGGESTED_MAYBE`` / ``NOTE_REFUSED_IN_WINDOW``).  Red before the spec fix, green after it.
* The section 4.3 side value type (S3): a ``SOURCES_DISAGREE`` side carries the kernel's typed value, never display text.
* delta6 SF1 / survivor M9: a KNOWN side is dated only by its *supporting* measured observations, never by a conflicting one
  (``placement == "supporting"`` -> ``!= "excluded"``).  Through the kernel this mutant is equivalent: the kernel places observations
  as ``conflicting`` only for a DISPUTED projection (kernel ``project.py`` rules 5-6), which is pinned below on real scenes; the unit
  case pins ``_side_of_point``'s own contract so it does not rest on that invariant alone.
* Mutation survivors of run 14 (carried, not proven equivalent) that a test can reach: O224 / O225 (the weak draw headlines
  ``INF_DRAW_MAYBE_ON`` / ``INF_DRAW_MAYBE_OFF`` were never exercised by DI-2: a draw read by two agreeing sources of one device is
  ``same_root_only``, so M1 says "may be"), O050-O052 (registry fail-closed branch for an entity that is neither quarantined nor
  listed under a registry device) and O252 (``answers._device`` for a device id the latest step does not list).
"""
from __future__ import annotations

import dataclasses
import json
import re
import types
from fractions import Fraction
from pathlib import Path

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.awareness import timeline as tl
from guppi.kernel import Status

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs" / "integration" / "DI-2-SPEC.md"
M1_TEMPLATES = json.loads((Path(__file__).parent / "fixtures" / "m1" / "TEMPLATES.json").read_text())["templates"]
TV_T = ("tv_a", "power")
PW = "sensor.plug_b_power"
# A backticked template-like name in the spec: DI-2 names drop the ``HH_`` prefix (``SHORT_STALE`` is ``HH_SHORT_STALE``).
NAME = re.compile(r"`((?:HH_)?(?:SHORT|NOTE|CHG|ROOM|CONF|SIDE|FRESH|M1|REG)_[A-Z0-9_]+)\*?`")


def _section(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end)]


def _known(name: str) -> bool:
    return name in answers.TEMPLATES or "HH_" + name in answers.TEMPLATES or name in M1_TEMPLATES


# --------------------------------------------------------------------------- spec names and quotes (hidden set C S1 / S2)

def test_every_template_name_in_spec_section_4_is_a_real_template():
    sec = " ".join(_section(SPEC.read_text(), "## 4. Behavior", "## 5. Kernel").split())      # the spec wraps lines
    # a retired name may appear once more as history ("first named X", "first drafts called it X"), never as the current name
    sec = re.sub(r"(?:first drafts called (?:it|them)|first named|earlier drafts called it) `[A-Z_]+`(?: / `[A-Z_]+`)?", "", sec)
    current = NAME.findall(sec)
    assert current, "the scan found no template names: the pattern is broken"
    assert sorted({n for n in current if not _known(n)}) == []


def test_spec_quotes_the_measured_stale_short_answer_verbatim():
    text = " ".join(SPEC.read_text().split())                      # the spec wraps lines; compare with single spaces
    assert answers.TEMPLATES["HH_SHORT_STALE"][1] in text
    assert answers.TEMPLATES["HH_SHORT_PROBABLY"][1] in text
    assert answers.TEMPLATES["HH_NOTE_MEDIA"][1] in text
    assert answers.TEMPLATES["HH_ROOM_REFUSED"][1] in text
    assert '("not known now; last reported ...")' not in text       # the old paraphrase (hidden set C S1)


def test_the_media_note_the_spec_names_is_the_one_the_code_emits(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media="idle"))), (h.at(15), h.snap(h.fresh_all(h.at(10), media="playing")))])
    ans = answers.changes(sc, h.layout(), "living room", since=h.at(6), now=h.at(20))
    oracle.changes_ok(ans)
    tids = [x.template for x in ans.lines]
    i = tids.index("HH_CHG_VALUE")
    assert ans.lines[i].subject == ("tv_a", "media_state") and tids[i + 1] == "HH_NOTE_MEDIA"
    assert "`NOTE_MEDIA`" in SPEC.read_text()                       # spec names drop the HH_ prefix (fix round 1)


# --------------------------------------------------------------------------- side value type (hidden set C S3)

def test_a_sources_disagree_side_value_is_the_kernels_typed_value(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_e="on", switch_f="off")))])
    conf = [c for c in hh.conflicts(sc, h.layout(), now=h.at(10)) if c.kind == "SOURCES_DISAGREE"]
    assert [c.subject for c in conf] == [("lamp_e", "power")]
    assert sorted((type(s.value), s.value) for s in conf[0].observed) == [(bool, False), (bool, True)]   # boolean: bool, not "on"
    draw = tl.observation_details(sc.kernel, hh.point(sc, ("tv_a", "draw_w"), h.at(10)))
    assert [(type(d.value), d.value) for d in draw] == [(Fraction, Fraction(80))]                       # number: Fraction
    media = tl.observation_details(sc.kernel, hh.point(sc, ("tv_a", "media_state"), h.at(10)))
    assert [(type(d.value), d.value) for d in media] == [(str, "playing")]                              # enum: str


# --------------------------------------------------------------------------- delta6 SF1 / M9

def _d(oid, basis, at, placement="supporting"):
    return types.SimpleNamespace(obs_id=oid, basis=basis, observed_at=at, placement=placement, value="off")


def test_m9_a_conflicting_measured_detail_never_dates_or_supports_a_known_side():
    p = types.SimpleNamespace(status=Status.KNOWN, estimate="off", observed_window=(h.at(3), h.at(12)), last_observed=None)
    details = (_d(1, "measured", h.at(8)), _d(2, "estimated", h.at(12)), _d(3, "measured", h.at(30), "conflicting"))
    s = hh._side_of_point(p, TV_T, details)
    assert (s.observed_at, s.basis) == (h.at(8), "MEASURED")                 # not t+30: a conflicting detail is not support
    # a conflicting measured detail cannot rescue a KNOWN side whose own support is all assumption: it fails closed
    s = hh._side_of_point(p, TV_T, (_d(2, "estimated", h.at(12)), _d(3, "measured", h.at(30), "conflicting")))
    assert s.basis == "ASSUMED"


def test_m9_the_kernel_places_conflicting_observations_only_on_a_disputed_point(tmp_path):
    """Why M9 survives the scene-level suite: for KNOWN / ESTIMATED points the kernel's conflicting bucket is always empty."""
    scenes = [
        [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_e="on", switch_f="off")))],                    # a dispute
        [(h.at(5), h.snap(h.fresh_all(h.at(0), load="off", tv_power="on")))],                       # a dispute on TV power
        [(h.at(2), h.snap([h.st(PW, "80", h.at(0))], sid="s1")),
         (h.at(4), h.snap([h.st(PW, "80", h.at(3), assumed=True)], sid="s2"))],                     # measured + agreeing assumption
    ]
    seen = set()
    for k, sched in enumerate(scenes):
        man = h.manifest_with_assumed("sim." + PW) if k == 2 else None
        sc = h.scene(tmp_path / str(k), sched, man=man)
        for target in sorted({r.target for r in sc.routes.values()}):
            p = hh.point(sc, target, h.at(10))
            placements = {d.placement for d in tl.observation_details(sc.kernel, p)}
            seen.add(p.status)
            if p.status is not Status.DISPUTED:
                assert "conflicting" not in placements, (k, target, p.status)
    assert {Status.KNOWN, Status.DISPUTED} <= seen


# --------------------------------------------------------------------------- run-14 survivors O224 / O225 (weak draw headlines)

def _same_root_draw(tmp_path, draw):
    """The plug's draw reported by its measured route and, agreeing, by the hub's #assumed route: two sources, one device root, so
    the draw point is ``same_root_only`` and M1's draw rule is the WEAK one ("may be")."""
    sched = [(h.at(2), h.snap([h.st(PW, draw, h.at(0))], sid="s1")), (h.at(4), h.snap([h.st(PW, draw, h.at(3), assumed=True)], sid="s2"))]
    sc = h.scene(tmp_path, sched, man=h.manifest_with_assumed("sim." + PW))
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(10))
    oracle.is_on_ok(ans)
    return ans


def test_o224_a_weak_high_draw_headline_gives_the_may_be_on_short_answer(tmp_path):
    ans = _same_root_draw(tmp_path, "80")
    assert ans.explanation.headline.template == "INF_DRAW_MAYBE_ON"
    assert ans.short.template == "HH_SHORT_MAYBE"
    assert ans.short.text == ('Not known. Nothing current reports "TV A" power; other readings suggest it may be "on", '
                              'but nothing has confirmed it.')


def test_o225_a_weak_low_draw_headline_gives_the_may_be_off_short_answer(tmp_path):
    ans = _same_root_draw(tmp_path, "1")
    assert ans.explanation.headline.template == "INF_DRAW_MAYBE_OFF"
    assert ans.short.template == "HH_SHORT_MAYBE"
    assert '"off"' in ans.short.text and "probably" not in ans.short.text


# --------------------------------------------------------------------------- run-14 survivors O050-O052 and O252

def test_o050_registry_sets_aside_an_unlisted_unquarantined_entity_as_orphan(tmp_path):
    """Recognition quarantines an entity with no listed device (reason ORPHAN), so ``registry``'s last branch is reached only if
    that invariant breaks.  The branch must still fail closed: set aside, level NONE, basis and reason ORPHAN, never grouped."""
    ents = [{"entity_id": e, "device_id": d, "platform": "x"} for e, d in h.ENTITY_DEVICE.items()]
    ents.append({"entity_id": "light.ghost", "device_id": None, "platform": "x"})
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0)), entities=ents))])
    step = sc.steps[-1]
    view = step.recognition.entities["light.ghost"]
    assert view.quarantined and view.quarantine_reasons == ("ORPHAN",)           # the invariant, through recognition
    broken = dataclasses.replace(view, device_id="dev_not_listed", quarantined=False, quarantine_reasons=())
    rec = dataclasses.replace(step.recognition, entities={**step.recognition.entities, "light.ghost": broken})
    sc2 = dataclasses.replace(sc, steps=(*sc.steps[:-1], dataclasses.replace(step, recognition=rec)))
    reg = hh.registry(sc2, h.layout())
    aside = [e for e in reg.set_aside if e.entity_id == "light.ghost"]
    assert aside == [hh.EntityEntry("light.ghost", "dev_not_listed", hh.Grouping("NONE", "ORPHAN"), ("ORPHAN",))]
    assert all(e.entity_id != "light.ghost" for d in reg.devices.values() for e in d.entities)


def test_o252_a_device_the_latest_step_does_not_list_is_named_by_its_quoted_id(tmp_path):
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0))))])
    assert answers._device(sc, "dev_not_listed") == '"dev_not_listed"'
    assert answers._device(sc, "dev_tv_a") == '"TV A"'


def test_a_link_on_another_resource_does_not_hide_a_suggestions_conflict(tmp_path):
    """Run 15 survivor O195 (household.py ``any`` -> ``all``): a resource is scanned for suggestion conflicts when any link names
    it, even when the household also has links on other resources."""
    from guppi.awareness.infer import Link
    extra = Link("R-MEDIA-POWER", ("spk_d", "media_state"), ("lamp_c", "power"), on=True, off=False)
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media="playing", draw="0", load=None)))],
                 link_set=h.links() + (extra,))
    conf = [c for c in hh.conflicts(sc, h.layout(), now=h.at(10)) if c.subject == ("tv_a", "power")]
    assert [c.kind for c in conf] == ["SUGGESTIONS_DISAGREE"]


# --------------------------------------------------------------------------- Bedrock follow-ups review, fix round 1 (B1 and (d))

def test_spec_names_templates_one_way_without_the_hh_prefix():
    """Review nit: the spec wrote most template names without ``HH_`` and a few with it.  One convention, stated once."""
    text = SPEC.read_text()
    assert "Template names in this spec drop the code's `HH_` prefix" in text
    assert sorted(set(re.findall(r"`HH_[A-Z0-9_]+`", text))) == []


def _lamp_c_assumed_route_to(m: dict, resource: str) -> dict:
    src = next(s for s in m["sources"] if s["source_id"] == "sim.light.lamp_c#assumed")
    src["target"] = dict(src["target"], resource=resource)
    groups: dict = {}                            # re-mark same_root as check_manifest wants it: on every group of one device and one
    for s in m["sources"]:                       # target with more than one source, and nowhere else
        groups.setdefault((s["device_id"], s["target"]["resource"], s["target"]["property"]), []).append(s)
    for group in groups.values():
        for s in group:
            s.pop("same_root", None)
            s.pop("same_root_why", None)
            if len(group) > 1:
                s.update(same_root=True, same_root_why="one device; its routes never both count")
    return m


def test_o360_a_silent_entity_with_two_routes_names_its_measured_route_target(tmp_path):
    """B1 / run-15 survivor O360 (``min`` -> ``max`` source for the "no report yet" line): the line for a silent entity is the one of
    its first source id, the measured route.  ``check_manifest`` lets an entity's ``#assumed`` route name another target, so the choice
    is visible: here Lamp C's assumed route speaks about Lamp E's power."""
    m = _lamp_c_assumed_route_to(h.manifest(), "lamp_e")
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_c=None)))], man=m)
    none = [x for x in answers.freshness_lines(sc, now=h.at(10)) if x.template == "HH_FRESH_SOURCE_NONE"]
    assert [x.subject for x in none if dict(x.slots)["entity"] == '"light.lamp_c"'] == [("lamp_c", "power")]
    assert ("lamp_e", "power") not in [x.subject for x in none]


def test_o360_variant_b_a_silent_entity_whose_assumed_route_is_on_another_device_shows_one_line_under_its_own_device(tmp_path):
    """Bedrock delta-1 should-fix 1 (mutant VB: the smallest source id per device instead of per entity).  Lamp C's ``#assumed``
    route names Lamp E's power on Lamp E's device, and the entity is not in the hub's registry list, so neither route is set aside.
    Lamp C is silent: exactly one "no report yet" line for it, in Lamp C's device block (its measured route, the smallest source
    id), present when only Lamp C's device is asked for and absent when only Lamp E's device is."""
    m = _lamp_c_assumed_route_to(h.manifest(), "lamp_e")
    next(s for s in m["sources"] if s["source_id"] == "sim.light.lamp_c#assumed")["device_id"] = "dev_lamp_e"
    m = _lamp_c_assumed_route_to(m, "lamp_e")                       # re-mark same_root for the moved route
    ents = [{"entity_id": e, "device_id": d, "platform": "x"} for e, d in h.ENTITY_DEVICE.items() if e != "light.lamp_c"]
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_c=None), entities=ents))], man=m)

    def lamp_c_none(devices):
        return [x for x in answers.freshness_lines(sc, now=h.at(10), devices=devices)
                if x.template == "HH_FRESH_SOURCE_NONE" and dict(x.slots)["entity"] == '"light.lamp_c"']
    everything = answers.freshness_lines(sc, now=h.at(10))
    assert [x.subject for x in lamp_c_none(None)] == [("lamp_c", "power")]
    heads = [i for i, x in enumerate(everything) if x.template.startswith("HH_FRESH_DEVICE")]
    at = everything.index(lamp_c_none(None)[0])
    block = max(i for i in heads if i < at)
    assert dict(everything[block].slots)["device"] == '"Lamp C"'               # under Lamp C's device, never Lamp E's
    assert len(lamp_c_none({"dev_lamp_c"})) == 1
    assert lamp_c_none({"dev_lamp_e"}) == []


def _rename_resource(m: dict, old: str, new: str) -> dict:
    for r in m["resources"]:
        if r["id"] == old:
            r["id"] = new
    for s in m["sources"]:
        if s["target"]["resource"] == old:
            s["target"] = dict(s["target"], resource=new)
    return m


def test_o511_o513_a_resource_named_power_without_a_power_property_has_no_power_answer(tmp_path):
    """Review (d) / survivors O511 and O513: a resource's properties are its declared and routed *property* names, never its id.  A
    manifest-valid resource whose id is ``power`` (the speaker, media only) still gets "a media session is not a power reading"."""
    m = _rename_resource(h.manifest(), "spk_d", "power")
    rooms = {("power" if k == "spk_d" else k): v for k, v in h.layout().items()}
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0))))], man=m)
    ans = answers.is_on(sc, rooms, "power", now=h.at(10))
    assert ans.short.template == "HH_SHORT_NO_POWER"
    assert answers.is_on(sc, rooms, "tv_a", now=h.at(10)).short.template != "HH_SHORT_NO_POWER"


def test_o466_o474_o542_rest_on_these_kernel_and_headline_facts(tmp_path):
    """Review (d): O466 / O474 (``and`` -> ``or`` in the STALE / EST short-answer guards) and O542 (``k > 0`` -> ``>=``) are argued
    equivalent in the pull request from three facts.  This pins the facts on real scenes (measured, assumed, stale, silent):
    1. the kernel sets ``last_observed`` only, and always, for STALE (``project.py`` rule 7), and ``estimate`` only for KNOWN /
       ESTIMATED, so a first-step point that is UNKNOWN equals the initial ``(UNKNOWN, None)`` and is never a change;
    2. ``is_on`` asks M1 for the power headline with ``prop="power"``, so every candidate is the power line, built from the same
       ``tl.observe`` call as ``household.point``: headline STALE <=> point STALE, headline EST <=> point ESTIMATED (when no
       DISPUTED / CROSSCHECK line, which ``_short`` answers first)."""
    from guppi.awareness.explain import explain as m1_explain
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_c=None, tv_power="on") + [h.st("light.lamp_c", "on", h.at(0),
                                                                                                    assumed=True)]))])
    seen = set()
    for now in (h.at(10), h.at(100), h.at(200), h.at(4000)):
        for res in ("tv_a", "lamp_c", "lamp_e"):
            p = hh.point(sc, (res, "power"), now)
            seen.add(p.status)
            assert (p.last_observed is not None) == (p.status is Status.STALE)
            assert p.estimate is None or p.status in (Status.KNOWN, Status.ESTIMATED)
            expl = m1_explain(sc, res, now=now, prop="power")
            tids = [x.template for x in expl.lines]
            if "DISPUTED" in tids or "CROSSCHECK" in tids:
                continue
            head = expl.headline.template if expl.headline is not None else None
            assert (head == "STALE") == (p.status is Status.STALE)
            assert (head == "EST") == (p.status is Status.ESTIMATED)
    assert {Status.KNOWN, Status.ESTIMATED, Status.STALE} <= seen
    tline = tl.timeline(sc.kernel, sc.steps, [("lamp_c", "power"), ("tv_a", "power")], hh.roots_of(sc))
    assert all(c.before == (Status.UNKNOWN, None) and c.kind in ("VALUE_CHANGED",) for c in tline.changes if c.step == sc.steps[0].index)


def test_spec_4_2_states_the_route_shapes_the_manifest_allows():
    text = " ".join(SPEC.read_text().split())
    assert "lets one entity's measured and `#assumed` routes name different targets or different devices" in text
    assert "exactly one `FRESH_SOURCE_NONE` line, the one of its smallest source id" in text
    assert "its measured route when it has one" in text                       # Bedrock delta 2 N1
    assert "otherwise its `#assumed` route (an entity may have only that one)" in text
