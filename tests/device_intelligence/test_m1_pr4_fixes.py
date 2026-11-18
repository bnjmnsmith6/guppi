"""DI-1 / M1 (offline awareness): Bedrock's PR #23 red-team must-fixes 1-6, ADV-56..70 where they apply, the tightened "probably"
rule, and the PR 2 carryovers (C4 non-circular, provenance and observation reasons through the choke point).  Written before the
code change (red first).  Every answer goes through m1_answers.answer, which checks it against the FROZEN TEMPLATES.json."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from fractions import Fraction

import pytest

import m1_answers as a
import m1_world as w
from guppi.awareness import explain as ex
from guppi.awareness import infer as inf
from guppi.awareness import timeline as tl
from guppi.awareness.timeline import Point
from guppi.kernel import Reason, Status
from m1_scenes import ENTITY_DEVICE, after, snap, st

T0 = w.T0
FRESH = after(T0, -5)
POWER, MEDIA, DRAW, LAMP = ("tv_a", "power"), ("tv_a", "media_state"), ("tv_a", "draw_w"), ("lamp_c", "power")
NOTE_TEXT = "simulated configuration; device not enrolled"          # literal on purpose: not imported from the code under test


def tids(expl):
    return a.templates(expl)


def only(expl, tid):
    line, = [l for l in expl.lines if l.template == tid]
    return line


def after_line(expl, tid):
    i = tids(expl).index(tid)
    return expl.lines[i + 1] if i + 1 < len(expl.lines) else None


def pt(target, status=Status.UNKNOWN, estimate=None, *, uncertainties=(), roots=("dev_x",)):
    return Point(target, T0, 1, status, estimate, None, (), tuple(uncertainties), (), (), (), None, 1 if estimate is not None else 0,
                 (), tuple(roots), len(roots), False, False, False)


class Proxy:
    """A kernel stand-in that changes only what the test names; everything else goes to the real kernel."""
    def __init__(self, kernel, *, extra_reasons=(), strip_note=False):
        self._k, self._extra, self._strip = kernel, tuple(extra_reasons), strip_note

    def __getattr__(self, name):
        return getattr(self._k, name)

    def explain(self, oid):
        e = self._k.explain(oid)
        if self._extra:
            obs = dict(e.observation, reasons=[*(e.observation.get("reasons") or []), *self._extra])
            e = replace(e, observation=obs)
        return e

    def events(self, kind=None):
        evs = self._k.events(kind) if kind is not None else self._k.events()
        if self._strip:
            evs = [dict(e, body=dict(e["body"], description="M1 source")) if e["kind"] == "source_registered" else e for e in evs]
        return evs


def proxied(tmp_path, schedule, *, manifest=None, **proxy):
    world, sc = a.scene(tmp_path, schedule, manifest=manifest)
    sc = replace(sc, kernel=Proxy(sc.kernel, **proxy))
    expl = ex.explain(sc, "tv_a", now=sc.steps[-1].received_at)
    a.conforms(expl)
    return expl


def _three_on_two_manifest():
    m = w.load_manifest()
    for s in m["sources"]:
        if s["entity_id"] == "binary_sensor.tv_a_power":
            s.update(same_root=True, same_root_why="two entities of one device")
            s["target"].pop("requires_corroboration", None)
    m["sources"].append({"source_id": "sim.switch.tv_a_power", "entity_id": "switch.tv_a_power", "device_id": "dev_tv_a", "assumed": False,
                         "target": {"resource": "tv_a", "property": "power", "ttl": 120, "basis": "measured"}, "simulated_owner": True,
                         "di_enrolled": False, "same_root": True, "same_root_why": "two entities of one device"})
    return m


ENTS3 = [*({"entity_id": e, "device_id": d, "platform": "x"} for e, d in ENTITY_DEVICE.items()),
         {"entity_id": "switch.tv_a_power", "device_id": "dev_tv_a", "platform": "x"}]
THREE_ON = [st("binary_sensor.tv_a_power", "on", FRESH), st("switch.tv_a_power", "on", FRESH), st("binary_sensor.plug_b_load", "on", FRESH)]


# --------------------------------------------------------------------------- must-fix 1: no "independent"

def test_mf1_no_template_says_independent():
    assert not [tid for tid, (_, text) in ex.TEMPLATES.items() if re.search(r"independen", text, re.I)]


def test_mf1_adv56_three_sources_on_two_devices_print_the_device_count_and_the_one_export_note(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap(THREE_ON, entities=ENTS3))], manifest=_three_on_two_manifest())
    line = only(expl, "OBS_AGREE")
    assert line.text == '"TV A" power reported "on" by 3 sources on 2 different devices (5 s ago, 2026-11-01T20:09:25Z).'
    assert after_line(expl, "OBS_AGREE").template == "NOTE_ONE_EXPORT"
    assert "independen" not in " ".join(a.texts(expl))


# --------------------------------------------------------------------------- must-fix 2: exact numbers, refuse bad draw/threshold

@pytest.mark.parametrize("value,text", [(Fraction(15), "15"), (Fraction("15.000001"), "15.000001"), (Fraction(1234567), "1234567"),
                                        (Fraction("0.5"), "0.5"), (Fraction("61.25"), "61.25")])
def test_mf2_adv60_numbers_render_exactly(value, text):
    assert ex.exact_number(value) == text


def test_mf2_a_non_terminating_number_is_refused_not_rounded():
    with pytest.raises(ValueError):
        ex.exact_number(Fraction(1, 3))


@pytest.mark.parametrize("threshold", [Fraction(0), Fraction(-5)])
def test_mf2_a_threshold_of_zero_or_below_is_refused(threshold):
    with pytest.raises(ValueError):
        inf.Link("R-DRAW", DRAW, POWER, threshold=threshold)


def test_mf2_adv61_a_negative_draw_is_refused_with_a_note():
    infs, notes = inf.infer({DRAW: pt(DRAW, Status.KNOWN, Fraction(-40)), POWER: pt(POWER)}, (a.LINKS[1],))
    assert infs == () and [n.code for n in notes] == ["DRAW_INVALID"]


@pytest.mark.parametrize("draw", [Fraction(15), Fraction("15.000001"), Fraction("7.6"), Fraction("29.9")])
def test_mf2_adv58_adv59_a_draw_near_the_threshold_suggests_nothing(draw):
    infs, notes = inf.infer({DRAW: pt(DRAW, Status.KNOWN, draw), POWER: pt(POWER)}, (a.LINKS[1],))
    assert infs == () and [n.code for n in notes] == ["DRAW_UNCLEAR"]


@pytest.mark.parametrize("draw,rule,prop", [(Fraction(30), "R-DRAW-POWER", "on"), (Fraction("7.5"), "R-DRAW-LOW", "off"),
                                            (Fraction(0), "R-DRAW-LOW", "off")])
def test_mf2_the_draw_rule_fires_only_at_twice_or_half_the_threshold(draw, rule, prop):
    # edited (Bedrock #24 re-check): the subject point has no roots, so nothing is carried and the strong rule applies
    (i,), _ = inf.infer({DRAW: pt(DRAW, Status.KNOWN, draw), POWER: pt(POWER, roots=())}, (a.LINKS[1],))
    assert (i.rule_id, i.proposition) == (rule, prop)


def test_mf2_adv58_at_answer_level_the_exact_draw_and_threshold_are_shown_and_nothing_is_suggested(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("sensor.plug_b_power", "15.000001", FRESH)]))], manifest=a.no_power_sources())
    assert only(expl, "NOTE_DRAW_UNCLEAR").text == ('Note: a draw of 15.000001 W is too close to the assumed 15 W standby threshold to '
                                                   'suggest anything about "TV A" power.')
    assert not [t for t in tids(expl) if t.startswith("INF_DRAW")]


# --------------------------------------------------------------------------- must-fix 3: agreement headline only with zero uncertainties

def _with_uncertainty(monkeypatch, target, reason):
    orig = tl.observe

    def patched(kernel, res, prop, **kw):
        p = orig(kernel, res, prop, **kw)
        return replace(p, uncertainties=(*p.uncertainties, reason)) if (res, prop) == target else p
    monkeypatch.setattr(tl, "observe", patched)


def test_mf3_adv70_agreement_with_any_uncertainty_is_not_the_agreement_line(tmp_path, monkeypatch):
    _with_uncertainty(monkeypatch, POWER, Reason.ORDER_UNCERTAIN)
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("binary_sensor.tv_a_power", "on", FRESH), st("binary_sensor.plug_b_load", "on", FRESH)]))])
    assert "OBS_AGREE" not in tids(expl)
    assert expl.headline.template == "OBS_REPORTED"
    assert [n.template for n in expl.headline_notes] and "order uncertain" in " ".join(n.text for n in expl.headline_notes)


def test_mf3_headline_notes_sit_directly_beside_the_headline(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("binary_sensor.plug_b_load", "on", FRESH), st("sensor.plug_b_power", "61", FRESH)]))])
    i = expl.lines.index(expl.headline)
    assert tuple(expl.lines[i + 1:i + 1 + len(expl.headline_notes)]) == expl.headline_notes
    assert all(n.kind == "NOTE" for n in expl.headline_notes)


# --------------------------------------------------------------------------- must-fix 4: unknown reason codes fail closed

def test_mf4_adv69_an_unknown_reason_is_noted_and_blocks_agreement_and_the_strong_inference(tmp_path):
    both = [st("binary_sensor.tv_a_power", "on", FRESH), st("binary_sensor.plug_b_load", "on", FRESH), st("media_player.tv_a", "playing", FRESH)]
    clean = proxied(tmp_path / "a", [(T0, snap(both))])
    dirty = proxied(tmp_path / "b", [(T0, snap(both))], extra_reasons=["mystery_code"])
    assert "OBS_AGREE" in tids(clean) and "OBS_AGREE" not in tids(dirty)
    assert "NOTE_UNKNOWN_REASON" in tids(dirty) and "INF_MEDIA_ON" not in tids(dirty)


def test_mf4_an_unknown_reason_on_the_source_is_carried_into_the_inference(tmp_path):
    # added after the checker pass: a mutant that dropped the carry survived the test above (power was KNOWN there)
    media = [st("media_player.tv_a", "playing", FRESH)]
    clean = proxied(tmp_path / "a", [(T0, snap(media))])
    dirty = proxied(tmp_path / "b", [(T0, snap(media))], extra_reasons=["mystery_code"])
    assert "INF_MEDIA_ON" in tids(clean) and "INF_CARRIED" not in tids(clean)
    assert "INF_MEDIA_ON" not in tids(dirty) and "INF_MEDIA_MAYBE" in tids(dirty)
    assert "a reason GUPPI does not recognize" in only(dirty, "INF_CARRIED").text


# --------------------------------------------------------------------------- must-fix 5: on/off labels match the property type

def test_mf5_adv62_a_string_label_on_a_boolean_subject_is_refused(tmp_path):
    links = (inf.Link("R-DRAW", ("lamp_c", "power"), LAMP, threshold=Fraction(15)),)
    with pytest.raises(ValueError):
        a.answer(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)]))], resource="lamp_c", links=links)


def test_mf5_check_links_accepts_matching_labels_and_refuses_the_rest():
    specs = {POWER: {"type": "enum", "values": ["on", "off"]}, LAMP: {"type": "boolean"}, DRAW: {"type": "number"},
             ("lamp_c", "draw_w"): {"type": "number"}}
    inf.check_links((inf.Link("R-DRAW", DRAW, POWER, threshold=Fraction(15)),), specs)
    inf.check_links((inf.Link("R-DRAW", ("lamp_c", "draw_w"), LAMP, on=True, off=False, threshold=Fraction(15)),), specs)
    for bad in (inf.Link("R-DRAW", DRAW, POWER, on="ON", threshold=Fraction(15)),
                inf.Link("R-DRAW", ("lamp_c", "draw_w"), LAMP, threshold=Fraction(15)),
                inf.Link("R-DRAW", ("x", "y"), POWER, threshold=Fraction(15)),
                inf.Link("R-DRAW", DRAW, ("nope", "power"), threshold=Fraction(15))):
        with pytest.raises(ValueError):
            inf.check_links((bad,), specs)


def test_mf5_adv62_boolean_power_and_a_high_draw_agree_without_a_crosscheck():
    link = inf.Link("R-DRAW", DRAW, POWER, on=True, off=False, threshold=Fraction(15))
    # edited (Bedrock #24 re-check): power on its own device, so the draw carries nothing and stays the strong rule
    infs, _ = inf.infer({DRAW: pt(DRAW, Status.KNOWN, Fraction(61)), POWER: pt(POWER, Status.KNOWN, True, roots=("dev_tv",))}, (link,))
    assert [i.rule_id for i in infs] == ["R-DRAW-POWER"]


def test_mf5_an_agreeing_draw_at_answer_level_makes_no_crosscheck(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("binary_sensor.plug_b_load", "on", FRESH), st("sensor.plug_b_power", "61", FRESH)]))])
    assert "INF_DRAW_MAYBE_ON" in tids(expl) and "CROSSCHECK" not in tids(expl)   # edited: same plug, so "may be" (#24 re-check)
    assert all(i.strength is inf.Strength.SUGGESTS for i in expl.inferences)


# --------------------------------------------------------------------------- must-fix 6: frozen oracle with value checks

def test_mf6_the_frozen_oracle_is_hash_pinned():
    raw = a.FROZEN.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == a.FROZEN_SHA256           # edited (Bedrock #24 re-check): the hash is pinned in code
    assert json.loads(raw)["templates"]


def test_mf6_the_code_matches_the_frozen_templates_exactly():
    assert {k: tuple(v) for k, v in ex.TEMPLATES.items()} == a.FROZEN_TEMPLATES
    assert {k: tuple(v) for k, v in ex.VOCAB.items()} == a.FROZEN_VOCAB


def test_mf6_adv66_a_template_edited_in_the_code_fails_the_oracle(tmp_path, monkeypatch):
    monkeypatch.setitem(ex.TEMPLATES, "OBS_REPORTED", ("OBSERVED", "{name} {prop} is {value}, confirmed and certain ({age}, {time})."))
    expl, _, _ = a._answer(tmp_path, [(T0, snap([st("binary_sensor.plug_b_load", "on", FRESH)]))])
    with pytest.raises(AssertionError):
        a.conforms(expl)


@pytest.mark.parametrize("tid,text", [
    ("OBS_AGREE", '"TV A" power reported "on" by 1 sources on 1 different devices (5 s ago, 2026-11-01T20:09:25Z).'),     # ADV-57
    ("OBS_AGREE", '"TV A" power reported "on" by 2 sources on 3 different devices (5 s ago, 2026-11-01T20:09:25Z).'),
    ("INF_CARRIED", "Note: the line above carries forward: no report yet."),                                                # ADV-68
    ("INF_MEDIA_ON", 'The media app reports "paused"; a playing session usually means the screen is showing something, which suggests "TV A" is '
                     'probably on, but nothing has confirmed its power state.'),
    ("INF_DRAW_ON", 'A draw of 15 W is at least twice an assumed 15 W standby threshold, which suggests "TV A" power is probably on; '
                    'not confirmed.'),
])
def test_mf6_the_oracle_checks_values_not_only_shape(tid, text):
    kind, _ = a.FROZEN_TEMPLATES[tid]
    with pytest.raises(AssertionError):
        a.conforms(ex.Explanation((ex.Line(kind, tid, (), text, None),), None))


def test_mf6_the_four_never_named_templates_render_exactly(tmp_path):
    expl, _, _ = a.answer(tmp_path / "a", [(T0, snap([st("binary_sensor.plug_b_load", "on", None)], captured=after(T0, 60)))])
    assert "Note: the snapshot says it was captured after it was received; the exporter clock looks wrong." in a.texts(expl)
    assert 'Note: a report for "TV A" power had no usable time (missing timestamp), so it is never treated as current.' in a.texts(expl)
    assert 'GUPPI has no current reading for "TV A" media state (no report yet).' in a.texts(expl)
    bad = st("media_player.tv_a", "playing", "2026-13-01T20:09:25+00:00")
    dropped, _, _ = a.answer(tmp_path / "b", [(T0, snap([bad]))])
    assert 'Note: the latest state entry for "media_player.tv_a" could not be read and was dropped.' in a.texts(dropped)


def test_should_fix_adv65_slot_text_is_never_re_substituted(tmp_path):
    owner = [{"about": "tv_a", "text": "{time} TV {age}", "at": after(T0, -60).isoformat()}]
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)], owner_records=owner))])
    assert only(expl, "OWNER").text.startswith('The owner recorded "{time} TV {age}" (1 min ago, ')


# --------------------------------------------------------------------------- the tightened "probably" rule (Bedrock Q1.2)

def test_q12_playing_with_no_uncertainty_is_probably_on_and_names_the_state_and_assumption(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))], manifest=a.no_power_sources())
    assert only(expl, "INF_MEDIA_ON").text == ('The media app reports "playing"; a playing session usually means the screen is showing something, which '
                                              'suggests "TV A" is probably on, but nothing has confirmed its power state.')


@pytest.mark.parametrize("state", ["paused", "buffering"])
def test_q12_adv64_paused_or_buffering_is_only_may_be_on(tmp_path, state):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", state, FRESH)]))], manifest=a.no_power_sources())
    assert only(expl, "INF_MEDIA_MAYBE").text == (f'The media app reports "{state}"; that suggests "TV A" may be on, but nothing has '
                                                 "confirmed its power state.")
    assert "INF_MEDIA_ON" not in tids(expl) and [i.rule_id for i in expl.inferences] == ["R-MEDIA-POWER-WEAK"]


def test_q12_playing_with_an_uncertainty_is_only_may_be_on(tmp_path, monkeypatch):
    _with_uncertainty(monkeypatch, MEDIA, Reason.ORDER_UNCERTAIN)
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))], manifest=a.no_power_sources())
    assert "INF_MEDIA_MAYBE" in tids(expl) and "INF_MEDIA_ON" not in tids(expl)


# --------------------------------------------------------------------------- should-fix items taken

def test_should_fix_adv63_empty_roots_on_the_read_point_count_as_shared():
    infs, _ = inf.infer({DRAW: pt(DRAW, Status.KNOWN, Fraction(61), roots=()), POWER: pt(POWER, Status.KNOWN, "on", roots=("dev_p",))},
                        (a.LINKS[1],))
    assert "shares_root_with_subject" in infs[0].uncertainties


def test_should_fix_adv67_a_crosscheck_renders_what_it_carries(tmp_path, monkeypatch):
    _with_uncertainty(monkeypatch, DRAW, Reason.ORDER_UNCERTAIN)       # corrected after the first run: the stale point carries nothing
    old = after(T0, -3 * 3600)
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("binary_sensor.plug_b_load", "off", old), st("sensor.plug_b_power", "61", FRESH)]))])
    assert after_line(expl, "CROSSCHECK").template == "INF_CARRIED"


def test_should_fix_media_silent_no_longer_says_idle_or_missing_for_every_case(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "idle", FRESH)]))], manifest=a.no_power_sources())
    assert only(expl, "NOTE_MEDIA_SILENT").text == 'Note: the media session says nothing reliable about "TV A" power right now.'


# --------------------------------------------------------------------------- PR 2 carryover: C4 derived from provenance, not a constant

def test_c4_the_note_is_shown_when_every_source_in_the_ledger_carries_it(tmp_path):
    expl = proxied(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))])
    assert expl.lines[0].template == "NOTE_NOT_ENROLLED" and NOTE_TEXT in expl.lines[0].text


def test_c4_a_source_whose_ledger_record_lacks_the_note_turns_it_into_a_provenance_warning(tmp_path):
    expl = proxied(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))], strip_note=True)
    assert expl.lines[0].template == "NOTE_PROVENANCE_UNKNOWN" and "NOTE_NOT_ENROLLED" not in tids(expl)
    assert NOTE_TEXT not in " ".join(a.texts(expl))
