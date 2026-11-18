"""DI-1 / M1 (offline awareness): labeled inferences from timeline points (spec section 6; critique D5, D7, D8, D9).

A closed rule table over projections only.  Nothing here writes, and nothing is ever observed or actionable: ``Inference.observed``
and ``Inference.actionable`` are constants False.  Inputs' uncertainties are carried forward into every inference (D5: carried,
not suppressed).  Strength never combines (D8): two rules agreeing stay two SUGGESTS.  The cross-check also compares against
stale, estimated and disputed answers, not only known ones (D7).  A draw rule with no declared threshold never fires (D9).

"Probably" rule (Bedrock PR #23 Q1.2), recorded in the spec: R-MEDIA-POWER (worded "probably on") needs a KNOWN "playing" session
with nothing carried (no uncertainty, not same-root with the subject); "paused", "buffering", or "playing" with anything carried
gives R-MEDIA-POWER-WEAK ("may be on").  R-DRAW suggests "on" only at draw >= 2 x threshold and "off" only at draw <= threshold / 2;
anything between is DRAW_UNCLEAR (no inference), a negative draw is DRAW_INVALID, and a threshold must be above zero.  An inference read from the subject's own device carries
``shares_root_with_subject`` (Bedrock ADV-52): it is never separate support.

Bedrock's #24 re-check: a draw inference that carries anything (an uncertainty, a same-device source, an unrecognized reason) is
R-DRAW-POWER-WEAK / R-DRAW-LOW-WEAK ("may be"), never "probably".  A threshold must be at least MIN_THRESHOLD_W and an exact
decimal, checked when the link is built.  A draw that cannot be used (estimated, stale, disputed, not an exact number) gives a
DRAW_NOT_USED note instead of silence.  Both factors (2x, 1/2) and the floor are fixed choices, not measured: the rule is uncalibrated."""
from __future__ import annotations

import enum
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Mapping, Sequence

from guppi.kernel import Status

MEDIA_ACTIVE = ("playing", "paused", "buffering")
MIN_THRESHOLD_W = 1                    # ADV-72: below 1 W a "standby threshold" says nothing; a fixed choice, not measured


def terminating(x) -> bool:
    """True for an int or Fraction that is an exact (terminating) decimal."""
    if isinstance(x, bool) or not isinstance(x, (int, Fraction)):
        return False
    d = Fraction(x).denominator
    for p in (2, 5):
        while d % p == 0:
            d //= p
    return d == 1


class Strength(str, enum.Enum):
    SUGGESTS = "suggests"
    CONTRADICTS = "contradicts"


@dataclass(frozen=True)
class Link:
    """Reviewed configuration: which point a rule reads and which subject it speaks about.  ``on``/``off`` are the subject's
    own labels (e.g. 'on'/'off' for an enum, True/False for a boolean).  ``threshold`` is ASSUMED data in watts, or None."""
    rule: str                          # 'R-MEDIA-POWER' | 'R-DRAW'
    source: tuple                      # (resource, property) read
    subject: tuple                     # (resource, property) spoken about
    on: Any = "on"
    off: Any = "off"
    threshold: Fraction | None = None

    def __post_init__(self):
        if self.threshold is not None and not (terminating(self.threshold) and Fraction(self.threshold) >= MIN_THRESHOLD_W):
            raise ValueError(f"a draw threshold must be an exact decimal of at least {MIN_THRESHOLD_W} W")


def check_links(links: Sequence[Link], specs: Mapping[tuple, Mapping]) -> None:
    """Fail closed unless every link reads and speaks about declared properties of the right type, and its on/off labels are the
    subject's own values (Bedrock PR #23 must-fix 5: a boolean True never meets a string 'on')."""
    for link in links:
        src, subj = specs.get(link.source), specs.get(link.subject)
        if src is None or subj is None:
            raise ValueError(f"{link.rule}: an undeclared property")
        if link.rule == "R-MEDIA-POWER" and src.get("type") != "enum":
            raise ValueError("R-MEDIA-POWER reads an enum media state")
        if link.rule == "R-DRAW" and src.get("type") != "number":
            raise ValueError("R-DRAW reads a number")
        if subj.get("type") == "boolean":
            ok = link.on is True and link.off is False
        elif subj.get("type") == "enum":
            vals = list(subj.get("values") or ())
            ok = isinstance(link.on, str) and isinstance(link.off, str) and link.on in vals and link.off in vals and link.on != link.off
        else:
            ok = False
        if not ok:
            raise ValueError(f"{link.rule}: on/off labels do not match the subject's type")


@dataclass(frozen=True)
class Inference:
    subject: tuple
    proposition: Any
    strength: Strength
    rule_id: str
    basis: tuple                       # the (resource, property) points it was derived from
    uncertainties: tuple               # carried forward from those points (D5), as reason codes, sorted
    assumptions: tuple                 # fixed assumption codes
    value: Any = None                  # the input value the rule read (display only)
    threshold: Any = None              # the ASSUMED threshold a draw rule used (display only)

    @property
    def observed(self) -> bool:
        return False

    @property
    def actionable(self) -> bool:
        return False


@dataclass(frozen=True)
class RuleNote:
    rule_id: str
    subject: tuple
    code: str                          # MEDIA_SAYS_NOTHING | NO_THRESHOLD | DRAW_UNCLEAR | DRAW_INVALID | DRAW_NOT_USED
    value: Any = None
    threshold: Any = None


def _carried(point) -> tuple:
    codes = {r.value if hasattr(r, "value") else str(r) for r in point.uncertainties}
    if point.same_root_only:
        codes.add("same_root_only")
    return tuple(sorted(codes))


def _shared(point, subject_point) -> bool:
    """ADV-52: an inference read from a point whose device roots overlap the subject's own supporting roots ('?' counts as
    overlapping) is the same evidence seen twice, never separate support."""
    if subject_point is None or not subject_point.roots:
        return False
    if not point.roots:                                   # no root at all counts like an unknown one (Bedrock ADV-63)
        return True
    return "?" in point.roots or "?" in subject_point.roots or bool(set(point.roots) & set(subject_point.roots))


def _carried_for(point, subject_point) -> tuple:
    codes = set(_carried(point))
    if _shared(point, subject_point):
        codes.add("shares_root_with_subject")
    return tuple(sorted(codes))


def _observed_value(point):
    if point.status in (Status.KNOWN, Status.ESTIMATED):
        return point.estimate, point.status
    if point.status is Status.STALE and point.last_observed is not None:
        return point.last_observed[0], point.status
    return None, point.status


def infer(points: Mapping[tuple, Any], links: Sequence[Link]) -> tuple[tuple, tuple]:
    """``points``: (resource, property) -> timeline Point at one ``now``.  Returns (inferences, notes), deterministic order."""
    inferences, notes = [], []
    for link in links:
        p = points.get(link.source)
        if p is None:
            continue
        if link.rule == "R-MEDIA-POWER":
            carried = _carried_for(p, points.get(link.subject))
            if p.status is Status.KNOWN and p.estimate == "playing" and not carried:
                inferences.append(Inference(link.subject, link.on, Strength.SUGGESTS, "R-MEDIA-POWER", (link.source,), carried,
                                            ("PLAYING_SESSION_USUALLY_MEANS_SCREEN_ON",), p.estimate))
            elif p.status is Status.KNOWN and p.estimate in MEDIA_ACTIVE:
                inferences.append(Inference(link.subject, link.on, Strength.SUGGESTS, "R-MEDIA-POWER-WEAK", (link.source,), carried,
                                            ("ACTIVE_SESSION_MAY_MEAN_SCREEN_ON",), p.estimate))
            else:
                notes.append(RuleNote("R-MEDIA-SILENT", link.subject, "MEDIA_SAYS_NOTHING"))
        elif link.rule == "R-DRAW":
            if link.threshold is None:
                notes.append(RuleNote("R-DRAW", link.subject, "NO_THRESHOLD"))
            elif p.status in (Status.ESTIMATED, Status.STALE, Status.DISPUTED):
                notes.append(RuleNote("R-DRAW", link.subject, "DRAW_NOT_USED", p.status.name))
            elif p.status is Status.KNOWN and not terminating(p.estimate):
                notes.append(RuleNote("R-DRAW", link.subject, "DRAW_NOT_USED", "NOT_EXACT"))
            elif p.status is Status.KNOWN:
                draw, t = Fraction(p.estimate), Fraction(link.threshold)
                if draw < 0:
                    notes.append(RuleNote("R-DRAW", link.subject, "DRAW_INVALID", draw, t))
                elif t / 2 < draw < 2 * t:
                    notes.append(RuleNote("R-DRAW", link.subject, "DRAW_UNCLEAR", draw, t))
                else:
                    high = draw >= 2 * t
                    carried = _carried_for(p, points.get(link.subject))
                    rule = ("R-DRAW-POWER" if high else "R-DRAW-LOW") + ("-WEAK" if carried else "")
                    inferences.append(Inference(link.subject, link.on if high else link.off, Strength.SUGGESTS, rule, (link.source,),
                                                carried, ("STANDBY_THRESHOLD_ASSUMED",), draw, t))
        else:
            raise ValueError("unknown rule")
    crosscheck = []
    by_subject: dict = {}
    for inf in inferences:
        by_subject.setdefault(inf.subject, []).append(inf)
    for subject, group in by_subject.items():
        if len({repr(i.proposition) for i in group}) > 1:
            crosscheck.append(Inference(subject, None, Strength.CONTRADICTS, "R-CROSSCHECK", tuple(sorted({b for i in group for b in i.basis})),
                                        tuple(sorted({u for i in group for u in i.uncertainties})), ("INFERENCES_DISAGREE",)))
        observed = points.get(subject)
        if observed is None:
            continue
        value, status = _observed_value(observed)
        if status is Status.DISPUTED or (value is not None and any(i.proposition != value for i in group)):
            crosscheck.append(Inference(subject, None, Strength.CONTRADICTS, "R-CROSSCHECK", (subject,),
                                        tuple(sorted({u for i in group for u in i.uncertainties} | set(_carried(observed)))),
                                        ("INFERENCE_DISAGREES_WITH_" + status.name,)))
    return tuple(inferences + crosscheck), tuple(notes)
