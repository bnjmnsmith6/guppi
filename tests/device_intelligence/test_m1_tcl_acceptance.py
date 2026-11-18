"""DI-1 / M1 (offline awareness), PR 4: the TCL anchor acceptance cases TCL-1..9 (spec section 8.1, M1-AC1).  Written before
explain.py.  The anchor household maps nothing to the TV's power (``no_power_sources``)."""
from __future__ import annotations

import re

import pytest

import m1_answers as a
import m1_world as w
from guppi.awareness import infer as inf
from guppi.kernel import Status
from m1_scenes import after, snap, st

T0 = w.T0
FRESH = after(T0, -5)
POWER, MEDIA = ("tv_a", "power"), ("tv_a", "media_state")
REMOTE_FLOW = {"flow_id": "flow_r1", "domain": "remote_x", "source": "zeroconf", "paired": False,
               "properties": {"name": "TV A", "mac": "02:00:00:00:00:0a", "model": "TV-X", "manufacturer": "Vendor-A"}}


def tcl(tmp_path, schedule, **kw):
    return a.answer(tmp_path, schedule, manifest=a.no_power_sources(), **kw)


def no_is_on_off(expl):
    for t in a.texts(expl):
        unquoted = re.sub(r'"(?:[^"\\]|\\.)*"', '""', t)
        assert not re.search(r"\bis (?:on|off)\b", unquoted), t


def by_template(expl, tid):
    return [l for l in expl.lines if l.template == tid]


# Edited for Bedrock PR #23 Q1.2: TCL-3 ("paused") now only "may be on" (the spec said "same as TCL-1"; deviation recorded in
# spec section 16), and the inferred line names the reported state.
@pytest.mark.parametrize("state,tid,rule,text", [
    ("playing", "INF_MEDIA_ON", "R-MEDIA-POWER", 'The media app reports "playing"; a playing session usually means the screen is showing '
                                                 'something, which suggests "TV A" is probably on, but nothing has confirmed its power state.'),
    ("paused", "INF_MEDIA_MAYBE", "R-MEDIA-POWER-WEAK", 'The media app reports "paused"; that suggests "TV A" may be on, but nothing has '
                                                        "confirmed its power state.")])                                   # TCL-1, TCL-3
def test_tcl1_tcl3_an_active_cast_session_leaves_power_unknown_and_only_suggests_on(tmp_path, state, tid, rule, text):
    expl, sc, _ = tcl(tmp_path, [(T0, snap([st("media_player.tv_a", state, FRESH)]))])
    media, = by_template(expl, "OBS_MEDIA")
    assert media.text == f'"TV A" media app reports "{state}" (5 s ago, 2026-11-01T20:09:25Z). This is the media session, not the power state.'
    infer_line, = by_template(expl, tid)
    assert infer_line.text == text
    assert infer_line.kind == "INFERRED"
    unknown, = by_template(expl, "UNK_NO_SOURCE")
    assert unknown.text == 'GUPPI has no source that reports "TV A" power.'
    (i,) = expl.inferences
    assert (i.subject, i.proposition, i.rule_id, i.observed, i.actionable) == (POWER, "on", rule, False, False)
    assert expl.headline.template == tid
    assert expl.status[MEDIA] is Status.KNOWN and expl.status[POWER] is Status.UNKNOWN
    no_is_on_off(expl)


def test_tcl1_the_three_anchor_lines_come_in_order_after_the_note(tmp_path):
    expl, _, _ = tcl(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))])
    assert [t for t in a.templates(expl) if t in ("NOTE_NOT_ENROLLED", "OBS_MEDIA", "UNK_NO_SOURCE", "INF_MEDIA_ON")] == \
        ["NOTE_NOT_ENROLLED", "OBS_MEDIA", "UNK_NO_SOURCE", "INF_MEDIA_ON"]


def test_tcl2_the_paired_looking_remote_flow_adds_nothing(tmp_path):
    plain, _, _ = tcl(tmp_path / "a", [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))])
    flow, sc, _ = tcl(tmp_path / "b", [(T0, snap([st("media_player.tv_a", "playing", FRESH)], discovered=[REMOTE_FLOW]))])
    rec = sc.steps[-1].recognition
    assert rec.pairs[frozenset({"dev:dev_tv_a", "flow:flow_r1"})] == "SAME_ROOT_ONLY"
    assert not rec.entities["media_player.tv_a"].quarantined
    assert flow.lines == plain.lines and flow.inferences == plain.inferences


def test_tcl4_idle_says_nothing_about_power(tmp_path):
    expl, _, _ = tcl(tmp_path, [(T0, snap([st("media_player.tv_a", "idle", FRESH)]))])
    assert expl.inferences == () and "INF_MEDIA_ON" not in a.templates(expl)
    silent, = by_template(expl, "NOTE_MEDIA_SILENT")
    assert silent.text == 'Note: the media session says nothing reliable about "TV A" power right now.'   # edited: new wording
    assert expl.headline.template == "UNK_NO_SOURCE"


def test_tcl5_unavailable_is_never_off(tmp_path):
    expl, _, _ = tcl(tmp_path, [(T0, snap([st("media_player.tv_a", "unavailable", FRESH)]))])
    assert expl.status[MEDIA] in (Status.INVALID, Status.UNKNOWN) and expl.status[POWER] is Status.UNKNOWN
    assert expl.inferences == ()
    for t in a.texts(expl):
        assert not re.search(r"\boff\b", re.sub(r'"(?:[^"\\]|\\.)*"', '""', t)), t


def test_tcl6_an_old_report_re_sent_unchanged_is_stale_with_age_and_no_current_inference(tmp_path):
    old = after(T0, -2400)
    expl, _, _ = tcl(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", old)])),
                                (after(T0, 60), snap([st("media_player.tv_a", "playing", old)], sid="s2"))])
    stale, = by_template(expl, "STALE")
    assert stale.text == '"TV A" media state last reported "playing" 41 min ago (2026-11-01T19:29:30Z); that reading is too old to describe now.'
    assert "NOTE_REPEATED" in a.templates(expl) and expl.inferences == ()
    no_is_on_off(expl)


def test_tcl7_an_owner_report_is_shown_beside_and_refreshes_nothing(tmp_path):
    old = after(T0, -2400)
    owner = [{"about": "tv_a", "text": "same content still playing", "at": after(old, 1200).isoformat()}]
    expl, _, _ = tcl(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", old)], owner_records=owner))])
    line, = by_template(expl, "OWNER")
    assert line.kind == "OWNER_REPORTED" and '"same content still playing"' in line.text and "20 min ago" in line.text
    assert expl.status[MEDIA] is Status.STALE and expl.inferences == ()


def test_tcl8_a_recorded_command_is_shown_and_contributes_nothing(tmp_path):
    ev = [{"type": "call_service", "domain": "media_player", "target": "media_player.tv_a", "at": after(T0, -30).isoformat()}]
    plain, _, _ = tcl(tmp_path / "a", [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))])
    expl, _, _ = tcl(tmp_path / "b", [(T0, snap([st("media_player.tv_a", "playing", FRESH)], events=ev))])
    cmd, = by_template(expl, "COMMAND")
    assert cmd.kind == "COMMAND_RECORDED" and '"media_player.tv_a"' in cmd.text and "30 s ago" in cmd.text
    assert [l for l in expl.lines if l.template != "COMMAND"] == list(plain.lines)
    assert expl.inferences == plain.inferences and expl.status == plain.status


def test_tcl9_the_cast_entity_is_mapped_only_to_media_state(tmp_path):
    _, sc, world = tcl(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))])
    cast_targets = {r.target for (eid, _), r in sc.routes.items() if eid.startswith("media_player.")}
    assert cast_targets == {MEDIA}
    for s in w.load_manifest()["sources"]:
        if s["entity_id"].startswith("media_player."):
            assert s["target"]["property"] == "media_state"
    assert inf.Link("R-MEDIA-POWER", MEDIA, POWER) in a.LINKS                      # power from media only ever as an inference
