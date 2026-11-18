"""DI-1 / M1 (offline awareness), PR 4: Bedrock PR #21 ADV-52.  One plug feeds both tv_a/power and tv_a/draw_w; a draw rule must never
"corroborate" the power report: same root across properties.  Written before the infer.py change (red first)."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from guppi.awareness import infer as inf
from test_m1_infer import DRAW, LINKS, POWER, pt


def _rooted(p, *roots):
    return replace(p, roots=tuple(sorted(roots)), independent_roots=len(roots))


def test_adv52_a_draw_inference_from_the_same_device_as_the_power_report_is_marked_same_root():
    power = _rooted(pt(POWER, inf.Status.KNOWN, "on"), "dev_plug_b")
    draw = _rooted(pt(DRAW, inf.Status.KNOWN, Fraction(61)), "dev_plug_b")
    (i,), _ = inf.infer({POWER: power, DRAW: draw}, LINKS[1:])
    # edited (Bedrock #24 re-check): a draw that carries the shared root is the weak rule ("may be")
    assert i.rule_id == "R-DRAW-POWER-WEAK" and "shares_root_with_subject" in i.uncertainties
    assert i.observed is False and i.actionable is False


def test_adv52_a_draw_inference_from_another_device_is_not_marked():
    power = _rooted(pt(POWER, inf.Status.KNOWN, "on"), "dev_tv_a")
    draw = _rooted(pt(DRAW, inf.Status.KNOWN, Fraction(61)), "dev_plug_b")
    (i,), _ = inf.infer({POWER: power, DRAW: draw}, LINKS[1:])
    assert "shares_root_with_subject" not in i.uncertainties


def test_adv52_an_unknown_root_on_either_side_is_treated_as_shared():
    power = _rooted(pt(POWER, inf.Status.KNOWN, "on"), "?")
    draw = _rooted(pt(DRAW, inf.Status.KNOWN, Fraction(61)), "dev_plug_b")
    (i,), _ = inf.infer({POWER: power, DRAW: draw}, LINKS[1:])
    assert "shares_root_with_subject" in i.uncertainties


def test_adv52_agreement_between_an_inference_and_an_observation_adds_nothing():
    power = _rooted(pt(POWER, inf.Status.KNOWN, "on"), "dev_plug_b")
    draw = _rooted(pt(DRAW, inf.Status.KNOWN, Fraction(61)), "dev_plug_b")
    infs, _ = inf.infer({POWER: power, DRAW: draw}, LINKS[1:])
    assert [i.strength for i in infs] == [inf.Strength.SUGGESTS]          # no CONSISTENT/CONFIRMS strength exists to add
    assert set(inf.Strength) == {inf.Strength.SUGGESTS, inf.Strength.CONTRADICTS}
