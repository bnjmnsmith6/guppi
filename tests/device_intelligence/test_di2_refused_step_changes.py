"""Bug fix (red first): a refused snapshot whose receipt stamp goes backwards must not appear as a reported change in
"what changed in <room>?".  Test a19, moved here from the adversarial suite (PR #50).  Synthetic DI-2 household only."""
from __future__ import annotations

import di2_answers as oracle
import di2_world as h
import di3_world as d3

LAMP_E, SWITCH_F = "light.lamp_e", "binary_sensor.switch_f_load"


def room(scene, name, since, now):
    ans = answers_changes(scene, name, since, now)
    oracle.changes_ok(ans)
    return ans


def answers_changes(scene, name, since, now):
    from guppi.awareness import answers
    return answers.changes(scene, h.layout(), name, since=since, now=now)


def change_texts(ans):
    return [x.text for x in ans.lines if x.template.startswith("HH_CHG_")]


def test_a19_a_refused_backwards_receipt_is_never_listed_as_a_reported_change(tmp_path):
    s = h.scene(tmp_path, [(h.at(5), h.snap([h.st(LAMP_E, "off", h.at(0))], sid="a")),
                           (h.at(15), h.snap([h.st(LAMP_E, "on", h.at(12))], sid="b")),
                           (h.at(10), h.snap([h.st(LAMP_E, "off", h.at(0))], sid="c"))])
    assert s.steps[2].refused == "replay:RECEIPT_BACKWARDS" and s.steps[2].ingested == ()
    ch = room(s, "bedroom", h.at(0), h.at(20))
    values = change_texts(ch)
    assert not any('then "off"' in v for v in values), values
    assert "HH_ROOM_REFUSED" in [x.template for x in ch.lines]


def test_a19b_two_agreeing_sources_both_change_and_a_backwards_refusal_follows(tmp_path):
    on = [h.st(LAMP_E, "on", h.at(0)), h.st(SWITCH_F, "on", h.at(0))]
    off = [h.st(LAMP_E, "off", h.at(12)), h.st(SWITCH_F, "off", h.at(12))]
    s = h.scene(tmp_path, [(h.at(5), h.snap(on, sid="a")), (h.at(15), h.snap(off, sid="b")),
                           (h.at(10), h.snap(on, sid="c"))])
    assert s.steps[2].refused == "replay:RECEIPT_BACKWARDS"
    values = change_texts(room(s, "bedroom", h.at(0), h.at(20)))
    assert not any('then "on"' in v for v in values), values


def test_a19c_control_an_ordinary_malformed_refusal_adds_no_change(tmp_path):
    s = h.scene(tmp_path, [(h.at(5), h.snap([h.st(LAMP_E, "off", h.at(0))], sid="a")),
                           (h.at(15), h.snap([h.st(LAMP_E, "on", h.at(12))], sid="b")),
                           (h.at(18), d3.bad())])
    values = change_texts(room(s, "bedroom", h.at(0), h.at(20)))
    assert values == ['"Lamp E" power: first reading "off" (2026-11-01T20:00:05Z).',
                      '"Lamp E" power: reported "off", then "on" (2026-11-01T20:00:15Z).']


def test_b1_a_backwards_refusal_is_in_the_window_by_arrival_order_even_when_since_is_after_its_stamp(tmp_path):
    """Bedrock round 1, edge 1: the refusal (stamped 10) arrived after the snapshot received at 15, so a window that starts
    at 12 still contains it and must say a snapshot was refused."""
    s = h.scene(tmp_path, [(h.at(5), h.snap([h.st(LAMP_E, "off", h.at(0))], sid="a")),
                           (h.at(15), h.snap([h.st(LAMP_E, "on", h.at(12))], sid="b")),
                           (h.at(10), h.snap([h.st(LAMP_E, "off", h.at(0))], sid="c"))])
    assert s.steps[2].refused == "replay:RECEIPT_BACKWARDS"
    ch = room(s, "bedroom", h.at(12), h.at(20))
    assert "HH_ROOM_REFUSED" in [x.template for x in ch.lines], [x.text for x in ch.lines]


def test_b1b_a_quiet_window_after_a_backwards_refusal_is_not_known_never_no_change(tmp_path):
    s = h.scene(tmp_path, [(h.at(5), h.snap([h.st(LAMP_E, "on", h.at(0))], sid="a")),
                           (h.at(15), h.snap([h.st(LAMP_E, "on", h.at(12))], sid="b")),
                           (h.at(10), h.snap([h.st(LAMP_E, "on", h.at(0))], sid="c"))])
    ch = room(s, "bedroom", h.at(12), h.at(20))
    assert ch.short.template == "HH_ROOM_UNSURE" and "HH_ROOM_REFUSED" in [x.template for x in ch.lines]


def test_c1_a_forward_malformed_refusal_is_not_listed_as_a_reported_change(tmp_path):
    """Bedrock round 1, edge 2: a malformed snapshot (refused, ingested nothing) received after the reading went stale is
    evaluated by the timeline at its own receipt time, so the view goes stale there.  A refused step reported nothing, so
    "what changed" must not list that as a reported change."""
    from datetime import timedelta as td
    s = h.scene(tmp_path, [(h.at(5), h.snap([h.st(LAMP_E, "on", h.at(0))], sid="a")), (h.at(100000), d3.bad())])
    assert s.steps[1].refused == "snapshot:FORMAT_UNKNOWN" and s.steps[1].ingested == ()
    ch = room(s, "bedroom", h.at(0), h.at(100000) + td(seconds=5))
    assert change_texts(ch) == ['"Lamp E" power: first reading "on" (2026-11-01T20:00:05Z).'], [x.text for x in ch.lines]
    assert "HH_ROOM_REFUSED" in [x.template for x in ch.lines]


def test_c1b_control_an_ordinary_malformed_refusal_after_staleness_adds_no_change(tmp_path):
    s = h.scene(tmp_path, [(h.at(5), h.snap([h.st(LAMP_E, "on", h.at(0))], sid="a")), (h.at(300), d3.bad())])
    assert s.steps[1].refused == "snapshot:FORMAT_UNKNOWN"
    ch = room(s, "bedroom", h.at(0), h.at(310))
    assert change_texts(ch) == ['"Lamp E" power: first reading "on" (2026-11-01T20:00:05Z).'], [x.text for x in ch.lines]


def test_c1c_a_backwards_refusal_after_a_future_malformed_refusal_lists_no_recovery(tmp_path):
    """A backwards refusal that arrived after a far-future malformed refusal must not be listed as a change either."""
    from datetime import timedelta as td
    s = h.scene(tmp_path, [(h.at(5), h.snap([h.st(LAMP_E, "on", h.at(0))], sid="a")),
                           (h.at(40), h.snap([h.st(LAMP_E, "on", h.at(38))], sid="b")),
                           (h.at(100000), d3.bad()),
                           (h.at(60), h.snap([h.st(LAMP_E, "on", h.at(58))], sid="c"))])
    assert s.steps[3].refused == "replay:RECEIPT_BACKWARDS"
    ch = room(s, "bedroom", h.at(0), h.at(100000) + td(seconds=20))
    assert change_texts(ch) == ['"Lamp E" power: first reading "on" (2026-11-01T20:00:05Z).'], [x.text for x in ch.lines]
