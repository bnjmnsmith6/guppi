"""DI-1 / M1 (offline awareness), PR 4: inference rules (spec section 6; critique D5, D7, D8, D9).  Written before infer.py was
re-instated (a draft of infer.py existed before these tests and was moved aside; disclosed in the PR)."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from guppi.awareness import infer as inf
from guppi.awareness.timeline import Point
from guppi.kernel import Reason, Status
import m1_world as w

MEDIA, POWER, DRAW = ("tv_a", "media_state"), ("tv_a", "power"), ("tv_a", "draw_w")
LINKS = (inf.Link("R-MEDIA-POWER", MEDIA, POWER), inf.Link("R-DRAW", DRAW, POWER, threshold=Fraction(15)))


def pt(target, status=Status.UNKNOWN, estimate=None, *, uncertainties=(), last=None, same_root=False):
    return Point(target, w.T0, 1, status, estimate, last, (), tuple(uncertainties), (), (), (), None, 1 if estimate is not None else 0,
                 (), (), 1, same_root, status is Status.KNOWN, False)   # edited (Bedrock PR #23): a single root is never actionable


def run(*points, links=LINKS):
    return inf.infer({p.target: p for p in points}, links)


@pytest.mark.parametrize("state,rule", [("playing", "R-MEDIA-POWER"), ("paused", "R-MEDIA-POWER-WEAK"), ("buffering", "R-MEDIA-POWER-WEAK")])
def test_an_active_media_session_suggests_power_on_and_is_never_observed(state, rule):
    # Edited for Bedrock PR #23 Q1.2: only "playing" with nothing carried is the strong rule.
    (i,), notes = run(pt(MEDIA, Status.KNOWN, state), pt(POWER))
    assert (i.subject, i.proposition, i.strength, i.rule_id) == (POWER, "on", inf.Strength.SUGGESTS, rule)
    assert i.observed is False and i.actionable is False and notes == ()


@pytest.mark.parametrize("status,state", [(Status.KNOWN, "idle"), (Status.KNOWN, "standby"), (Status.KNOWN, "off"), (Status.STALE, "playing"),
                                          (Status.UNKNOWN, None), (Status.INVALID, None), (Status.ESTIMATED, "playing"), (Status.DISPUTED, None)])
def test_anything_else_from_media_says_nothing_about_power(status, state):
    infs, notes = run(pt(MEDIA, status, state), pt(POWER))
    assert infs == () and [n.code for n in notes] == ["MEDIA_SAYS_NOTHING"]


def test_draw_above_and_below_the_threshold():
    (hi,), _ = run(pt(DRAW, Status.KNOWN, Fraction(61)), pt(POWER), links=LINKS[1:])
    (lo,), _ = run(pt(DRAW, Status.KNOWN, Fraction(3)), pt(POWER), links=LINKS[1:])
    assert (hi.rule_id, hi.proposition, lo.rule_id, lo.proposition) == ("R-DRAW-POWER", "on", "R-DRAW-LOW", "off")
    assert hi.observed is False and lo.actionable is False


def test_adv34_no_threshold_means_no_draw_rule_never_a_default():
    infs, notes = run(pt(DRAW, Status.KNOWN, Fraction(61)), pt(POWER), links=(inf.Link("R-DRAW", DRAW, POWER),))
    assert infs == () and [n.code for n in notes] == ["NO_THRESHOLD"]


def test_adv33_uncertainties_are_carried_forward():
    (i,), _ = run(pt(DRAW, Status.KNOWN, Fraction(61), uncertainties=(Reason.MEANING_UNCORROBORATED, Reason.ORDER_UNCERTAIN)), pt(POWER),
                  links=LINKS[1:])
    assert i.uncertainties == ("meaning_uncorroborated", "order_uncertain")


def test_same_root_only_is_carried_as_an_uncertainty():
    (i,), _ = run(pt(MEDIA, Status.KNOWN, "playing", same_root=True), pt(POWER), links=LINKS[:1])
    assert "same_root_only" in i.uncertainties


def test_adv32_two_agreeing_rules_stay_two_suggests_never_combined():
    infs, _ = run(pt(MEDIA, Status.KNOWN, "playing"), pt(DRAW, Status.KNOWN, Fraction(61)), pt(POWER))
    assert [(i.rule_id, i.strength) for i in infs] == [("R-MEDIA-POWER", inf.Strength.SUGGESTS), ("R-DRAW-POWER", inf.Strength.SUGGESTS)]


def test_disagreeing_rules_produce_a_crosscheck_and_no_winner():
    infs, _ = run(pt(MEDIA, Status.KNOWN, "playing"), pt(DRAW, Status.KNOWN, Fraction(2)), pt(POWER))
    assert [i.rule_id for i in infs] == ["R-MEDIA-POWER", "R-DRAW-LOW", "R-CROSSCHECK"]
    assert infs[-1].strength is inf.Strength.CONTRADICTS and infs[-1].proposition is None


@pytest.mark.parametrize("power", [pt(POWER, Status.KNOWN, "off"), pt(POWER, Status.STALE, None, last=("off", w.T0, Fraction(3 * 3600))),
                                   pt(POWER, Status.ESTIMATED, "off"), pt(POWER, Status.DISPUTED)])
def test_adv31_d7_crosscheck_also_compares_with_stale_estimated_and_disputed(power):
    infs, _ = run(pt(DRAW, Status.KNOWN, Fraction(61)), power, links=LINKS[1:])
    assert [i.rule_id for i in infs] == ["R-DRAW-POWER", "R-CROSSCHECK"]


def test_agreeing_with_a_known_answer_adds_no_crosscheck():
    infs, _ = run(pt(DRAW, Status.KNOWN, Fraction(61)), pt(POWER, Status.KNOWN, "on"), links=LINKS[1:])
    assert [i.rule_id for i in infs] == ["R-DRAW-POWER"]


def test_inferences_cannot_be_made_observed_or_actionable():
    (i,), _ = run(pt(MEDIA, Status.KNOWN, "playing"), links=LINKS[:1])
    with pytest.raises(Exception):
        i.observed = True
    with pytest.raises(Exception):
        replace(i, actionable=True)


def test_an_unknown_rule_is_refused():
    with pytest.raises(ValueError):
        run(pt(MEDIA, Status.KNOWN, "playing"), links=(inf.Link("R-GUESS", MEDIA, POWER),))
