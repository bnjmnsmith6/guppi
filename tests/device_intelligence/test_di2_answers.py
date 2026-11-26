"""DI-2 (offline household awareness): "is the TV on?" and "what changed in the living room?" (spec 4.4; plan HH-26..40).
Written before the code.  Every answer goes through the frozen oracle."""
from __future__ import annotations

import json
import re

import pytest

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers
from guppi.awareness import timeline as tl
from guppi.kernel import Status

Q = re.compile(r'"(?:[^"\\]|\\.)*"')


def bare(text: str) -> str:
    """Line text with quoted slots removed: what GUPPI itself says."""
    return Q.sub('""', text)


def ask(tmp_path, schedule, resource="tv_a", now=None):
    sc = h.scene(tmp_path, schedule)
    ans = answers.is_on(sc, h.layout(), resource, now=now or h.at(10))
    oracle.is_on_ok(ans)
    return ans, sc


def room(tmp_path, schedule, name, since, now):
    sc = h.scene(tmp_path, schedule)
    ans = answers.changes(sc, h.layout(), name, since=since, now=now)
    oracle.changes_ok(ans)
    return ans, sc


def _all_text(ans):
    return [ans.short.text] + [x.text for x in ans.lines]


def test_hh26_playing_alone_is_not_known_with_a_probably_suggestion(tmp_path):
    ans, sc = ask(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media="playing", draw=None, load=None)))])
    assert ans.short.template == "HH_SHORT_PROBABLY"
    assert ans.short.text == ('Not known. Nothing current reports "TV A" power; other readings suggest it is probably "on", '
                              'but nothing has confirmed it.')
    assert not any(re.search(r"\bis on\b", bare(t)) for t in _all_text(ans))
    roots = {r.source_id: r.device_id for r in sc.routes.values()}
    assert tl.observe(sc.kernel, "tv_a", "power", now=h.at(10), roots=roots, upto_seq=sc.steps[-1].last_seq, steps=sc.steps).status is Status.UNKNOWN


@pytest.mark.parametrize("media", ["paused", "buffering"])
def test_hh27_paused_or_buffering_may_be_on(tmp_path, media):
    ans, _ = ask(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media=media, draw=None, load=None)))])
    assert ans.short.template == "HH_SHORT_MAYBE"


def test_hh27b_playing_with_a_carried_uncertainty_may_be_on(tmp_path):
    states = h.fresh_all(h.at(0), media=None, draw=None, load=None)
    states.append(h.st("media_player.tv_a", "playing", h.at(605)))          # clock ahead: carried uncertainty
    ans, _ = ask(tmp_path, [(h.at(5), h.snap(states))])
    assert ans.short.template in ("HH_SHORT_MAYBE", "HH_SHORT_UNKNOWN")
    assert ans.short.template != "HH_SHORT_PROBABLY"


def test_hh28_the_playing_vs_zero_watts_conflict_is_unclear(tmp_path):
    ans, _ = ask(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media="playing", draw="0", load=None)))])
    assert ans.short.template == "HH_SHORT_CONFLICT"
    assert ans.short.text == 'Unclear. Readings about "TV A" power point different ways, and GUPPI does not pick one.'
    tids = [x.template for x in ans.lines]
    assert "HH_CONF_SUGGESTIONS" in tids
    i = tids.index("HH_CONF_SUGGESTIONS")
    assert {x.kind for x in ans.lines[i + 1:i + 5]} == {"OBSERVED", "INFERRED"}
    assert [c.kind for c in ans.conflicts] == ["SUGGESTIONS_DISAGREE"]


def test_hh29_two_devices_reporting_on_is_was_reported_never_is_on(tmp_path):
    ans, _ = ask(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media=None, draw=None, load="on", tv_power="on")))])
    assert ans.short.template in ("HH_SHORT_REPORTED", "HH_SHORT_REPORTED_UNCERTAIN")
    assert "was reported" in ans.short.text
    assert not any(re.search(r"\bis on\b", bare(t)) for t in _all_text(ans))
    tids = [x.template for x in ans.lines]
    if "OBS_AGREE" in tids:
        assert "NOTE_ONE_EXPORT" in tids


def test_hh30_a_stale_power_report_is_not_known_now(tmp_path):
    ans, _ = ask(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media=None, draw=None, load="on")))], now=h.at(300))
    assert ans.short.template == "HH_SHORT_STALE"
    assert ans.short.text == 'Not known now. The last power report for "TV A" said "on", but it is too old to describe now.'


@pytest.mark.parametrize("states", [
    h.fresh_all(h.at(0), media="unavailable", draw=None, load=None),
    h.fresh_all(h.at(0), media=None, draw=None, load=None),
])
def test_hh31_unavailable_or_nothing_is_unknown_never_off(tmp_path, states):
    ans, _ = ask(tmp_path, [(h.at(5), h.snap(states))])
    assert ans.short.template == "HH_SHORT_UNKNOWN"
    assert not re.search(r"\boff\b", bare(ans.short.text))


def test_hh32_a_speaker_with_no_power_property_never_gets_a_media_based_answer(tmp_path):
    ans, _ = ask(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), spk="playing")))], resource="spk_d")
    assert ans.short.template == "HH_SHORT_NO_POWER"
    assert ans.short.text == 'Not known. GUPPI has no power property for "Speaker D"; a media session is not a power reading.'


def _two_steps(first: dict, second: dict, *, t2=60):
    return [(h.at(5), h.snap(h.fresh_all(h.at(0), **first), sid="s1")), (h.at(t2 + 5), h.snap(h.fresh_all(h.at(t2), **second), sid="s2"))]


def test_hh33_living_room_changes_are_listed_in_order_with_the_media_note_and_nothing_from_the_bedroom(tmp_path):
    sched = _two_steps(dict(media="idle", lamp_c="off", lamp_e="off", switch_f="off"),
                       dict(media="playing", lamp_c="on", lamp_e="on", switch_f="on"))
    ans, _ = room(tmp_path, sched, "living room", since=h.at(30), now=h.at(70))
    assert ans.short.text == 'Reported changes in "living room" after 2026-11-01T20:00:30Z up to 2026-11-01T20:01:10Z:'
    texts = [x.text for x in ans.lines]
    assert texts == [
        '"Lamp C" power: reported "off", then "on" (2026-11-01T20:01:05Z).',
        '"TV A" media state: reported "idle", then "playing" (2026-11-01T20:01:05Z).',
        'Note: a media-state change is a change in the media session, not proof that "TV A" turned on or off.',
        "Note: this lists changes in what sources reported, not checked changes in the room; suggestions are not listed as changes.",
    ]
    bed, _ = room(tmp_path / "bed", sched, "bedroom", since=h.at(30), now=h.at(70))
    assert [x.template for x in bed.lines][:1] == ["HH_CHG_VALUE"] and "Lamp E" in bed.lines[0].text


def test_hh34_a_quiet_window_says_no_reported_change_and_a_refused_snapshot_is_noted(tmp_path):
    sched = _two_steps({}, {})
    ans, _ = room(tmp_path, sched, "living room", since=h.at(30), now=h.at(70))
    assert ans.short.template == "HH_ROOM_NONE"
    assert [x.template for x in ans.lines] == ["HH_ROOM_CAVEAT"]
    bad = json.loads(h.snap(h.fresh_all(h.at(62)), sid="s3"))
    bad["synthetic"] = False
    ans2, _ = room(tmp_path / "r", sched + [(h.at(68), json.dumps(bad).encode())], "living room", since=h.at(30), now=h.at(70))
    # amended after Bedrock review by decision D-DI2-1 (spec section 10; plan HH-34 amended): was HH_ROOM_NONE
    assert ans2.short.template == "HH_ROOM_UNSURE"
    assert [x.template for x in ans2.lines] == ["HH_ROOM_REFUSED", "HH_ROOM_CAVEAT"]


def test_hh35_staleness_and_disputes_in_the_window_are_never_turned_off(tmp_path):
    later = [s for s in h.fresh_all(h.at(195)) if s["entity_id"] != "sensor.plug_b_power"]
    sched = [(h.at(5), h.snap(h.fresh_all(h.at(0)), sid="s1")), (h.at(200), h.snap(later, sid="s2"))]
    ans, _ = room(tmp_path, sched, "living room", since=h.at(100), now=h.at(200))
    tids = [x.template for x in ans.lines]
    assert "HH_CHG_STALE" in tids
    assert '"TV A" power draw: the last reading became too old to describe now (2026-11-01T20:03:20Z).' in [x.text for x in ans.lines]
    assert not any(re.search(r"turned (on|off)|switched", bare(x.text)) for x in ans.lines if x.template != "HH_NOTE_MEDIA")
    sched2 = _two_steps(dict(lamp_e="on", switch_f="on"), dict(lamp_e="on", switch_f="off"))
    bed, _ = room(tmp_path / "b", sched2, "bedroom", since=h.at(30), now=h.at(70))
    assert [x.template for x in bed.lines][:1] == ["HH_CHG_DISPUTED"]


def test_hh36_a_command_then_an_assumed_state_is_shown_as_command_and_assumed_never_observed(tmp_path):
    ev = [{"type": "call_service", "domain": "light", "service": "SERVICE_A", "target": "light.lamp_c", "at": h.at(58).isoformat()}]
    second = [s for s in h.fresh_all(h.at(60)) if s["entity_id"] != "light.lamp_c"] + [h.st("light.lamp_c", "on", h.at(60), assumed=True)]
    sched = [(h.at(5), h.snap(h.fresh_all(h.at(0), lamp_c=None), sid="s1")), (h.at(65), h.snap(second, sid="s2", events=ev))]
    ans, _ = room(tmp_path, sched, "living room", since=h.at(30), now=h.at(70))
    texts = [x.text for x in ans.lines]
    assert 'A command was recorded for "light.lamp_c" (2026-11-01T20:00:58Z); a command is not evidence of its result.' in texts
    lamp = [x for x in ans.lines if x.subject == ("lamp_c", "power")]
    assert [x.template for x in lamp] == ["HH_CHG_ASSUMED"]
    assert lamp[0].kind == "ESTIMATED"


def test_hh37_an_inferred_power_suggestion_is_never_listed_as_a_change(tmp_path):
    sched = _two_steps(dict(media="idle", draw=None, load=None), dict(media="playing", draw=None, load=None))
    ans, _ = room(tmp_path, sched, "living room", since=h.at(30), now=h.at(70))
    assert not [x for x in ans.lines if x.subject == ("tv_a", "power")]
    assert all(x.kind != "INFERRED" for x in ans.lines)


def test_hh38_bad_questions_are_refused(tmp_path):
    from datetime import datetime
    sc = h.scene(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0))))])
    with pytest.raises(ValueError, match="household:ROOM_UNKNOWN"):
        answers.changes(sc, h.layout(), "garage", since=h.at(0), now=h.at(10))
    with pytest.raises(ValueError):
        answers.changes(sc, h.layout(), "living room", since=datetime(2026, 11, 1, 20, 0), now=h.at(10))
    with pytest.raises(ValueError):
        answers.changes(sc, h.layout(), "living room", since=h.at(20), now=h.at(10))
    with pytest.raises(ValueError):
        answers.is_on(sc, h.layout(), "tv_a", now=datetime(2026, 11, 1, 20, 0))
    with pytest.raises(ValueError):
        answers.is_on(sc, h.layout(), "garage_door", now=h.at(10))


def test_hh39_answers_are_deterministic(tmp_path):
    sched = _two_steps(dict(media="idle", lamp_e="on", switch_f="off"), dict(media="playing", draw="0", load=None))
    sc = h.scene(tmp_path, sched)
    a = [answers.is_on(sc, h.layout(), "tv_a", now=h.at(70)), answers.changes(sc, h.layout(), "living room", since=h.at(0), now=h.at(70))]
    b = [answers.is_on(sc, h.layout(), "tv_a", now=h.at(70)), answers.changes(sc, h.layout(), "living room", since=h.at(0), now=h.at(70))]
    assert [(x.short, x.lines) for x in a] == [(x.short, x.lines) for x in b]
    assert answers.freshness_lines(sc, now=h.at(70)) == answers.freshness_lines(sc, now=h.at(70))
    assert answers.registry_lines(sc, h.layout()) == answers.registry_lines(sc, h.layout())


def test_hh40_the_template_table_equals_the_frozen_copy_and_bans_overclaims():
    assert {k: tuple(v) for k, v in answers.TEMPLATES.items()} == oracle.FROZEN_TEMPLATES
    assert {k: tuple(v) for k, v in answers.VOCAB.items() if k in oracle.FROZEN_VOCAB} == oracle.FROZEN_VOCAB
    assert oracle.banned_in_templates() == []
    assert not set(answers.TEMPLATES) & set(oracle.m1.FROZEN_TEMPLATES)


def test_hh40b_the_oracle_rejects_a_drifted_line(tmp_path):
    from dataclasses import replace
    ans, _ = ask(tmp_path, [(h.at(5), h.snap(h.fresh_all(h.at(0), media="playing", draw=None, load=None)))])
    bad = replace(ans.short, text=ans.short.text.replace("Not known.", "The TV is on."))
    with pytest.raises(AssertionError):
        oracle.line_ok(bad)
    wrong = replace(ans, short=replace(ans.short, template="HH_SHORT_REPORTED", text='"TV A" power was reported "on"; the readings are below.'))
    with pytest.raises(AssertionError):
        oracle.is_on_ok(wrong)
