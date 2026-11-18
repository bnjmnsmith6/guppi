"""DI-1 / M1 (offline awareness): Bedrock's re-check of PR #24 (must-fixes 1 and 4, ADV-72..80, ADV-84, the uncalibrated wording).
Written before the code change (red first).  Every answer goes through m1_answers, which checks it against the FROZEN templates."""
from __future__ import annotations

from fractions import Fraction

import pytest

import m1_answers as a
import m1_world as w
from guppi.awareness import explain as ex
from guppi.awareness import infer as inf
from guppi.awareness.explain import Explanation
from guppi.kernel import Reason, Status
from m1_scenes import after, snap, st
from test_m1_pr4_fixes import DRAW, POWER, _with_uncertainty, proxied, pt

T0 = w.T0
FRESH = after(T0, -5)
PROBABLY = "probably"


def tids(expl):
    return a.templates(expl)


def after_line(expl, tid):
    i = tids(expl).index(tid)
    return expl.lines[i + 1]


def draw_only(watts="61"):
    return [(T0, snap([st("sensor.plug_b_power", watts, FRESH)]))]


# --------------------------------------------------------------------------- must-fix 1: a draw that carries anything says "may be"

def test_a_clean_draw_still_says_probably(tmp_path):
    expl, _, _ = a.answer(tmp_path, draw_only())
    assert "INF_DRAW_ON" in tids(expl) and "INF_CARRIED" not in tids(expl)


def test_adv73_a_draw_carrying_an_uncertainty_says_may_be(tmp_path, monkeypatch):
    _with_uncertainty(monkeypatch, DRAW, Reason.ORDER_UNCERTAIN)
    expl, _, _ = a.answer(tmp_path, draw_only())
    line = [l for l in expl.lines if l.template.startswith("INF_DRAW")]
    assert [l.template for l in line] == ["INF_DRAW_MAYBE_ON"]
    assert "may be on" in line[0].text and PROBABLY not in line[0].text
    assert after_line(expl, "INF_DRAW_MAYBE_ON").template == "INF_CARRIED"


def test_adv73_a_draw_from_the_subjects_own_device_says_may_be(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("binary_sensor.plug_b_load", "on", FRESH), st("sensor.plug_b_power", "61", FRESH)]))])
    assert "INF_DRAW_ON" not in tids(expl) and "INF_DRAW_MAYBE_ON" in tids(expl)
    assert "same device" in after_line(expl, "INF_DRAW_MAYBE_ON").text


def test_adv73b_a_draw_with_an_unrecognized_reason_says_may_be(tmp_path):
    expl = proxied(tmp_path, draw_only(), extra_reasons=["mystery_code"])
    assert "INF_DRAW_ON" not in tids(expl) and "INF_DRAW_MAYBE_ON" in tids(expl)
    assert not [l for l in expl.lines if l.kind == "INFERRED" and PROBABLY in l.text]


def test_a_low_draw_carrying_something_says_may_be_off(monkeypatch, tmp_path):
    _with_uncertainty(monkeypatch, DRAW, Reason.ORDER_UNCERTAIN)
    expl, _, _ = a.answer(tmp_path, draw_only("2"))
    assert "INF_DRAW_MAYBE_OFF" in tids(expl) and "INF_DRAW_OFF" not in tids(expl)


def test_infer_level_weak_draw_rules():
    links = (inf.Link("R-DRAW", DRAW, POWER, threshold=Fraction(15)),)
    (i,), _ = inf.infer({DRAW: pt(DRAW, Status.KNOWN, 61, uncertainties=(Reason.ORDER_UNCERTAIN,)), POWER: pt(POWER)}, links)
    assert i.rule_id == "R-DRAW-POWER-WEAK" and i.uncertainties
    (i,), _ = inf.infer({DRAW: pt(DRAW, Status.KNOWN, 61), POWER: pt(POWER, roots=())}, links)
    assert i.rule_id == "R-DRAW-POWER" and i.uncertainties == ()


# --------------------------------------------------------------------------- ADV-72, ADV-74: thresholds checked when the link is built

@pytest.mark.parametrize("t", [Fraction(1, 1000), Fraction(1, 2), Fraction(1, 3), Fraction(31, 3)])
def test_adv72_adv74_a_tiny_or_non_terminating_threshold_is_refused_at_the_link(t):
    with pytest.raises(ValueError):
        inf.Link("R-DRAW", DRAW, POWER, threshold=t)


@pytest.mark.parametrize("t", [1, Fraction(15), Fraction(5, 2), Fraction(9, 8)])
def test_a_sane_threshold_is_accepted(t):
    inf.Link("R-DRAW", DRAW, POWER, threshold=t)


# --------------------------------------------------------------------------- ADV-75: a dropped draw is noted, not silent

@pytest.mark.parametrize("status,estimate,why", [
    (Status.ESTIMATED, 61, "ESTIMATED"), (Status.STALE, None, "STALE"), (Status.DISPUTED, None, "DISPUTED"),
    (Status.KNOWN, 61.0, "NOT_EXACT"), (Status.KNOWN, Fraction(1, 3), "NOT_EXACT")])
def test_adv75_infer_notes_a_draw_it_cannot_use(status, estimate, why):
    links = (inf.Link("R-DRAW", DRAW, POWER, threshold=Fraction(15)),)
    infs, notes = inf.infer({DRAW: pt(DRAW, status, estimate), POWER: pt(POWER)}, links)
    assert infs == () and [(n.code, n.value) for n in notes] == [("DRAW_NOT_USED", why)]


def test_adv75_a_stale_draw_is_noted_in_the_answer(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("sensor.plug_b_power", "61", after(T0, -3 * 3600))]))])
    line = [l for l in expl.lines if l.template == "NOTE_DRAW_NOT_USED"]
    assert [l.text for l in line] == ['Note: the power draw reading for "TV A" was not used to suggest anything about power: it is too old to describe now.']


# --------------------------------------------------------------------------- uncalibrated, in the text users see

def test_any_suggestion_comes_with_the_uncalibrated_note_once(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH), st("sensor.plug_b_power", "61", FRESH)]))],
                          manifest=a.no_power_sources())
    notes = [l for l in expl.lines if l.template == "NOTE_RULE_OF_THUMB"]
    assert len(notes) == 1 and "uncalibrated" in notes[0].text


def test_the_uncalibrated_note_sits_beside_an_inference_headline(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "playing", FRESH)]))], manifest=a.no_power_sources())
    assert expl.headline.template == "INF_MEDIA_ON"
    assert "NOTE_RULE_OF_THUMB" in [l.template for l in expl.headline_notes]


def test_no_suggestion_no_uncalibrated_note(tmp_path):
    expl, _, _ = a.answer(tmp_path, [(T0, snap([st("media_player.tv_a", "idle", FRESH)]))], manifest=a.no_power_sources())
    assert "NOTE_RULE_OF_THUMB" not in tids(expl)


# --------------------------------------------------------------------------- ADV-84: a per-observation reason blocks agreement

def test_adv84_a_known_reason_on_a_supporting_report_blocks_the_agreement_line(tmp_path):
    both = [st("binary_sensor.tv_a_power", "on", FRESH), st("binary_sensor.plug_b_load", "on", FRESH)]
    clean = proxied(tmp_path / "a", [(T0, snap(both))])
    marked = proxied(tmp_path / "b", [(T0, snap(both))], extra_reasons=[Reason.ORDER_UNCERTAIN.value])
    assert "OBS_AGREE" in tids(clean) and "OBS_AGREE" not in tids(marked)


# --------------------------------------------------------------------------- must-fix 4 and ADV-78/80: the oracle checks structure

def _expl(*lines):
    return Explanation(tuple(lines), lines[0] if lines else None)


def _l(tid, **slots):
    return ex._line(tid, None, **slots)


AGREE = dict(name='"TV A"', prop="power", value='"on"', n="2", roots="2", age="5 s ago", time="2026-11-01T20:09:25Z")


def test_adv78_the_oracle_requires_the_hub_export_note_right_after_agreement():
    a.conforms(_expl(_l("OBS_AGREE", **AGREE), _l("NOTE_ONE_EXPORT")))
    with pytest.raises(AssertionError):
        a.conforms(_expl(_l("OBS_AGREE", **AGREE)))
    with pytest.raises(AssertionError):
        a.conforms(_expl(_l("OBS_AGREE", **AGREE), _l("NOTE_EXPORTER_CLOCK"), _l("NOTE_ONE_EXPORT")))


def test_adv80_the_oracle_refuses_a_dispute_of_zero_reports():
    with pytest.raises(AssertionError):
        a.conforms(_expl(_l("DISPUTED", name='"TV A"', prop="power", n="0")))
    a.conforms(_expl(_l("DISPUTED", name='"TV A"', prop="power", n="2")))


def test_adv80b_the_oracle_refuses_may_be_from_playing_with_nothing_carried():
    rot = _l("NOTE_RULE_OF_THUMB")
    with pytest.raises(AssertionError):
        a.conforms(_expl(_l("INF_MEDIA_MAYBE", value='"playing"', name='"TV A"'), rot))
    a.conforms(_expl(_l("INF_MEDIA_MAYBE", value='"playing"', name='"TV A"'), _l("INF_CARRIED", carried="order uncertain"), rot))
    a.conforms(_expl(_l("INF_MEDIA_MAYBE", value='"paused"', name='"TV A"'), rot))


def test_the_oracle_refuses_probably_with_something_carried():
    with pytest.raises(AssertionError):
        a.conforms(_expl(_l("INF_DRAW_ON", watts="61", threshold="15", name='"TV A"', prop="power"),
                         _l("INF_CARRIED", carried="order uncertain"), _l("NOTE_RULE_OF_THUMB")))


def test_the_oracle_requires_the_uncalibrated_note_with_a_suggestion():
    with pytest.raises(AssertionError):
        a.conforms(_expl(_l("INF_DRAW_ON", watts="61", threshold="15", name='"TV A"', prop="power")))


# --------------------------------------------------------------------------- the frozen oracle's hash lives in code

def test_the_frozen_hash_is_pinned_in_the_oracle_not_beside_the_fixture():
    import hashlib
    assert hashlib.sha256(a.FROZEN.read_bytes()).hexdigest() == a.FROZEN_SHA256
    assert not (a.FROZEN.parent / "TEMPLATES.sha256").exists()


# --------------------------------------------------------------------------- PR 2 carryover: where the refusal tests already live

def test_basis_required_and_malformed_attribute_refusals_are_tested_elsewhere():
    from pathlib import Path
    here = Path(__file__).parent
    assert "ADV-42" in (here / "test_m1_governance_redteam.py").read_text()
    assert "ADV-43" in (here / "test_m1_adapter_redteam.py").read_text()


def test_the_oracle_refuses_a_threshold_below_the_floor():   # added after the checker pass (the floor check survived a mutant)
    with pytest.raises(AssertionError):
        a.conforms(_expl(_l("INF_DRAW_ON", watts="2", threshold="0.5", name='"TV A"', prop="power"), _l("NOTE_RULE_OF_THUMB")))
    a.conforms(_expl(_l("INF_DRAW_ON", watts="2", threshold="1", name='"TV A"', prop="power"), _l("NOTE_RULE_OF_THUMB")))
