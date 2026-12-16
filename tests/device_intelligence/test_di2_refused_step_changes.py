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
    ch = room(s, "bedroom", h.at(16), h.at(20))
    assert ch.short.template == "HH_ROOM_UNSURE" and "HH_ROOM_REFUSED" in [x.template for x in ch.lines]
