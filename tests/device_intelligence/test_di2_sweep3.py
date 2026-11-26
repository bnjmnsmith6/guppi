"""DI-2 (offline household awareness): the re-check 3 wording sweep, pinned.  Written AFTER the fix (post-code, disclosed in
DI-2-RESULTS.md section 10): it records, for every DI-2 template and vocabulary word containing report / reported / reading /
observed / measured, either its assumed-basis variant or why no assumed value can reach it, and fails when a new template with such
a word is added without a classification.  The reachability claims are checked here or in test_di2_review3.py.  Synthetic only."""
from __future__ import annotations

import re

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers
from guppi.awareness import household as hh

KEYWORDS = re.compile(r"report|reading|observed|measured", re.IGNORECASE)

# template -> ("VARIANT", the assumed-basis template) | ("SELF", why it is itself the assumed form) | ("NO_ASSUMED", why not)
SWEEP = {
    "HH_SHORT_REPORTED": ("NO_ASSUMED", "M1 OBS_* head only for a KNOWN point; KNOWN needs a measured supporting claim (kernel rule 6)"),
    "HH_SHORT_REPORTED_UNCERTAIN": ("NO_ASSUMED", "as HH_SHORT_REPORTED"),
    "HH_SHORT_CONFLICT": ("VARIANT", "HH_SHORT_CONFLICT_ASSUMED"),
    "HH_SHORT_CONFLICT_ASSUMED": ("SELF", "names the hub's assumption, not measured"),
    "HH_SHORT_STALE": ("VARIANT", "HH_SHORT_STALE_ASSUMED"),
    "HH_SHORT_STALE_ASSUMED": ("SELF", "the hub last assumed; not measured"),
    "HH_SHORT_ASSUMED": ("SELF", "Not measured. The hub assumes"),
    "HH_SHORT_PROBABLY": ("NO_ASSUMED", "INF_* head only when power is not KNOWN/ESTIMATED/STALE/DISPUTED; inferences read KNOWN points only"),
    "HH_SHORT_MAYBE": ("NO_ASSUMED", "as HH_SHORT_PROBABLY"),
    "HH_SHORT_UNKNOWN": ("NO_ASSUMED", "negation with no value slot ('no current reading')"),
    "HH_SHORT_NO_POWER": ("NO_ASSUMED", "negation with no value slot ('not a power reading')"),
    "HH_CONF_SOURCES": ("VARIANT", "HH_CONF_SOURCES_ASSUMED"),
    "HH_CONF_SOURCES_ASSUMED": ("SELF", "names the hub's assumption, not measured"),
    "HH_CONF_READING": ("VARIANT", "HH_CONF_READING_ASSUMED"),
    "HH_CONF_READING_ASSUMED": ("SELF", "the hub's assumption (not measured)"),
    "HH_CONF_SUGGESTIONS": ("NO_ASSUMED", "its sides are the basis points of inferences, which are KNOWN only, so MEASURED"),
    "HH_CONF_IDENTITY": ("NO_ASSUMED", "no value slot; set-aside entries are never ingested (replay: quarantined -> skipped)"),
    "HH_SIDE_REPORT": ("VARIANT", "HH_SIDE_ASSUMED"),
    "HH_SIDE_POINT": ("VARIANT", "HH_SIDE_POINT_ASSUMED"),
    "HH_SIDE_POINT_DISPUTED": ("VARIANT", "HH_SIDE_POINT_DISPUTED_ASSUMED"),
    "HH_SIDE_POINT_DISPUTED_ASSUMED": ("SELF", "including the hub's assumption (not measured)"),
    "HH_SIDE_POINT_NONE": ("NO_ASSUMED", "value None: negation with no value slot ('No current reading')"),
    "HH_SIDE_ASSUMED": ("SELF", "Assumed, not measured"),
    "HH_SIDE_POINT_ASSUMED": ("SELF", "Assumed, not measured"),
    "HH_SIDE_INFERRED": ("NO_ASSUMED", "an inference ('not observed'); its basis is a KNOWN point"),
    "HH_FRESH_DEVICE": ("VARIANT", "HH_FRESH_DEVICE_ASSUMED"),
    "HH_FRESH_DEVICE_ASSUMED": ("SELF", "the hub's assumption"),
    "HH_FRESH_DEVICE_NONE": ("NO_ASSUMED", "NO_REPORTS only when no route of the device, #assumed included, has any observation"),
    "HH_FRESH_SOURCE": ("VARIANT", "HH_FRESH_SOURCE_ASSUMED"),
    "HH_FRESH_SOURCE_EXCLUDED": ("VARIANT", "HH_FRESH_SOURCE_EXCLUDED_ASSUMED"),
    "HH_FRESH_SOURCE_ASSUMED": ("SELF", "the hub's assumed state (not measured); verdict words from the assumed map"),
    "HH_FRESH_SOURCE_EXCLUDED_ASSUMED": ("SELF", "the hub's assumed state (not measured)"),
    "HH_FRESH_SOURCE_NONE": ("NO_ASSUMED", "only when the entity has no observation on any route, #assumed included"),
    "HH_FRESH_HELD": ("VARIANT", "HH_FRESH_HELD_ASSUMED"),
    "HH_FRESH_HELD_ASSUMED": ("SELF", "an earlier hub assumption (not measured)"),
    "HH_REG_HINT_INFERRED": ("NO_ASSUMED", "a registry inference ('not observed'); no value slot"),
    "HH_ROOM_HEAD": ("VARIANT", "HH_ROOM_HEAD_ASSUMED"),
    "HH_ROOM_HEAD_ASSUMED": ("SELF", "including the hub's assumptions (not measured)"),
    "HH_ROOM_NONE": ("NO_ASSUMED", "only when no change of any basis is listed (every change kind renders a line)"),
    "HH_CHG_FIRST": ("NO_ASSUMED", "after is KNOWN: an ESTIMATED after renders HH_CHG_ASSUMED first"),
    "HH_CHG_VALUE": ("VARIANT", "HH_CHG_VALUE_ASSUMED"),
    "HH_CHG_VALUE_ASSUMED": ("SELF", "the hub assumed X (not measured); 'then Y was reported' is the KNOWN after value"),
    "HH_CHG_RECOVERED": ("NO_ASSUMED", "after is KNOWN: an ESTIMATED after renders HH_CHG_ASSUMED first"),
    "HH_CHG_ASSUMED": ("SELF", "the hub now assumes; not measured"),
    "HH_CHG_STALE": ("VARIANT", "HH_CHG_STALE_ASSUMED"),
    "HH_CHG_STALE_ASSUMED": ("SELF", "the hub's last assumption; not measured"),
    "HH_CHG_UNKNOWN": ("VARIANT", "HH_CHG_UNKNOWN_ASSUMED"),
    "HH_CHG_INVALID": ("VARIANT", "HH_CHG_INVALID_ASSUMED"),
    "HH_CHG_INVALID_ASSUMED": ("SELF", "the hub's latest assumed value; not measured"),
    "HH_ROOM_ASIDE": ("NO_ASSUMED", "no value slot; set-aside entries are never ingested (replay: quarantined -> skipped)"),
    "HH_ROOM_CAVEAT": ("VARIANT", "HH_ROOM_CAVEAT_ASSUMED"),
    # after Bedrock re-check 4 (HH-21h, D-DI2-5): DI-2 lines that replace M1 STALE / OBS_* lines when the basis is not measured
    "HH_M1_STALE_ASSUMED": ("SELF", "the hub last assumed; not measured (replaces M1 STALE)"),
    "HH_M1_OBS_MEASURED": ("NO_ASSUMED", "counts and times the measured supporting observations only (replaces M1 OBS_*)"),
    "HH_M1_OBS_MEDIA_MEASURED": ("NO_ASSUMED", "as HH_M1_OBS_MEASURED (replaces M1 OBS_MEDIA)"),
    "HH_M1_OBS_ASSUMED": ("SELF", "the hub's assumption; not measured, not counted as a source"),
}
VOCAB_SWEEP = {
    ("verdict", "replaced by a newer report"): ("VARIANT", "replaced by a newer assumption"),
    ("flag", "re-sent a report with an unchanged time"): ("VARIANT", "re-sent the hub's assumed state with an unchanged time"),
    ("reason", "observed after now"): ("SELF", "the kernel's reason name for an event time after now; in the assumed freshness "
                                               "template the line already says 'the hub's assumed state (not measured)'"),
}


def test_every_template_with_report_wording_is_classified():
    found = {t for t, (_, text) in answers.TEMPLATES.items() if KEYWORDS.search(text)}
    assert found == set(SWEEP), (sorted(found - set(SWEEP)), sorted(set(SWEEP) - found))
    for tid, (cls, what) in SWEEP.items():
        assert cls in ("VARIANT", "SELF", "NO_ASSUMED"), tid
        if cls == "VARIANT":
            assert what in answers.TEMPLATES and answers.TEMPLATES[what][0] != "OBSERVED", tid
            assert answers.TEMPLATES[what] == tuple(oracle.FROZEN_TEMPLATES[what]), what
        if cls == "SELF":
            assert answers.TEMPLATES[tid][0] != "OBSERVED", tid


def test_every_vocabulary_word_with_report_wording_is_classified():
    found = {(slot, w) for slot, words in answers.VOCAB.items() for w in words if KEYWORDS.search(w)}
    variants = {what for cls, what in VOCAB_SWEEP.values() if cls == "VARIANT"}
    assert found - variants == set(VOCAB_SWEEP), sorted(found - variants)
    for (slot, _), (cls, what) in VOCAB_SWEEP.items():
        if cls == "VARIANT":
            assert what in answers.VOCAB[slot]


def test_suggestion_conflict_sides_are_measured_and_an_assumed_media_session_suggests_nothing(tmp_path):
    """HH_CONF_SUGGESTIONS: the sides are KNOWN basis points (MEASURED); an assumed Cast session yields no inference at all."""
    sc = h.scene(tmp_path / "a", [(h.at(1), h.snap(h.fresh_all(h.at(0), media="playing", draw="0", load=None)))])
    conf = [c for c in hh.conflicts(sc, h.layout(), now=h.at(10)) if c.kind == "SUGGESTIONS_DISAGREE"]
    assert conf and {s.basis for c in conf for s in c.observed} == {"MEASURED"}
    sc = h.scene(tmp_path / "b", [(h.at(1), h.snap([h.st("media_player.tv_a", "playing", h.at(0), assumed=True),
                                                    h.st("sensor.plug_b_power", "0", h.at(0))]))],
                 man=h.manifest_with_assumed("sim.media_player.tv_a"))
    assert hh.point(sc, ("tv_a", "media_state"), h.at(10)).status.name == "ESTIMATED"
    assert not [c for c in hh.conflicts(sc, h.layout(), now=h.at(10)) if c.kind == "SUGGESTIONS_DISAGREE"]
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(10))
    oracle.is_on_ok(ans)
    # the only suggestion rests on the measured draw (R-DRAW-LOW); the assumed session suggests nothing
    assert {i.rule_id for i in ans.explanation.inferences if i.subject == ("tv_a", "power")} == {"R-DRAW-LOW"}
    assert (ans.short.template, dict(ans.short.slots)["value"]) == ("HH_SHORT_PROBABLY", '"off"')


def test_a_fresh_assumption_alone_never_reaches_a_reported_short_answer_or_first_reading(tmp_path):
    """HH_SHORT_REPORTED*, HH_CHG_FIRST, HH_CHG_RECOVERED: an ESTIMATED point gives SHORT_ASSUMED and CHG_ASSUMED instead."""
    sc = h.scene(tmp_path, [(h.at(10), h.snap([h.st("light.lamp_c", "on", h.at(8), assumed=True)])),
                            (h.at(300), h.snap([], sid="s2")),
                            (h.at(310), h.snap([h.st("light.lamp_c", "on", h.at(305), assumed=True)], sid="s3"))])
    assert answers.is_on(sc, h.layout(), "lamp_c", now=h.at(20)).short.template == "HH_SHORT_ASSUMED"
    room = answers.changes(sc, h.layout(), "living room", since=h.at(0), now=h.at(315))
    oracle.changes_ok(room)
    assert [x.template for x in room.lines if x.template.startswith("HH_CHG_")] == \
        ["HH_CHG_ASSUMED", "HH_CHG_STALE_ASSUMED", "HH_CHG_ASSUMED"]
