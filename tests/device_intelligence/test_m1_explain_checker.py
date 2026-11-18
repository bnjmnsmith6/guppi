"""DI-1 / M1 (offline awareness), PR 4: cases from the PR 4 checker's mutation pass on explain.py.  Four mutations survived the
pre-registered tests; these were written AFTER the code to kill them (disclosed in the PR)."""
from __future__ import annotations

import m1_answers as a
import m1_world as w
from m1_scenes import after, snap, st

T0 = w.T0
FRESH = after(T0, -5)


def test_an_uncorroborated_single_report_says_so(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("binary_sensor.tv_a_power", "on", FRESH)]))])
    assert 'Note: "TV A" power carries an uncertainty: meaning uncorroborated.' in a.texts(expl)


def test_an_owner_record_about_another_resource_is_not_shown(tmp_path):
    owner = [{"about": "lamp_c", "text": "lamp is fine", "at": after(T0, -60).isoformat()}]
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)], owner_records=owner))])
    assert "OWNER" not in a.templates(expl)


def test_an_old_gap_is_not_reported_once_the_entity_is_back(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)])), (after(T0, 20), snap([], sid="s2")),
                                     (after(T0, 40), snap([st("media_player.tv_a", "playing", after(T0, 35))], sid="s3"))])
    assert "NOTE_GAP" not in a.templates(expl)


def test_owner_text_is_redacted_and_capped_like_device_text(tmp_path):
    secret = "sk-live-0123456789abcdef0123456789abcdef"
    owner = [{"about": "tv_a", "text": f"token {secret} " + "x" * 100, "at": after(T0, -60).isoformat()}]
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)], owner_records=owner))])
    line, = [l for l in expl.lines if l.template == "OWNER"]
    assert "0123456789abcdef" not in line.text and "x" * 100 not in line.text
