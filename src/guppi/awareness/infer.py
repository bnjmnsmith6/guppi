"""DI-1 / M1 (offline awareness): labeled inferences from timeline points (spec section 6; critique D5, D7, D8, D9).

A closed rule table over projections only.  Nothing here writes, and nothing is ever observed or actionable: ``Inference.observed``
and ``Inference.actionable`` are constants False.  Inputs' uncertainties are carried forward into every inference (D5: carried,
not suppressed).  Strength never combines (D8): two rules agreeing stay two SUGGESTS.  The cross-check also compares against
stale, estimated and disputed answers, not only known ones (D7).  A draw rule with no declared threshold never fires (D9).  An inference read from the subject's own device carries
``shares_root_with_subject`` (Bedrock ADV-52): it is never separate support."""
from __future__ import annotations

import enum
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Mapping, Sequence

from guppi.kernel import Status

MEDIA_ACTIVE = ("playing", "paused", "buffering")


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
    code: str                          # MEDIA_SAYS_NOTHING | NO_THRESHOLD


def _carried(point) -> tuple:
    codes = {r.value if hasattr(r, "value") else str(r) for r in point.uncertainties}
    if point.same_root_only:
        codes.add("same_root_only")
    return tuple(sorted(codes))


def _shared(point, subject_point) -> bool:
    """ADV-52: an inference read from a point whose device roots overlap the subject's own supporting roots ('?' counts as
    overlapping) is the same evidence seen twice, never separate support."""
    if subject_point is None or not point.roots or not subject_point.roots:
        return False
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
            if p.status is Status.KNOWN and p.estimate in MEDIA_ACTIVE:
                inferences.append(Inference(link.subject, link.on, Strength.SUGGESTS, "R-MEDIA-POWER", (link.source,),
                                            _carried_for(p, points.get(link.subject)),
                                            ("MEDIA_SESSION_USUALLY_MEANS_SCREEN_ON",), p.estimate))
            else:
                notes.append(RuleNote("R-MEDIA-SILENT", link.subject, "MEDIA_SAYS_NOTHING"))
        elif link.rule == "R-DRAW":
            if link.threshold is None:
                notes.append(RuleNote("R-DRAW", link.subject, "NO_THRESHOLD"))
            elif p.status is Status.KNOWN and isinstance(p.estimate, (int, Fraction)) and not isinstance(p.estimate, bool):
                high = Fraction(p.estimate) > link.threshold
                inferences.append(Inference(link.subject, link.on if high else link.off, Strength.SUGGESTS,
                                            "R-DRAW-POWER" if high else "R-DRAW-LOW", (link.source,),
                                            _carried_for(p, points.get(link.subject)),
                                            ("STANDBY_THRESHOLD_ASSUMED",), Fraction(p.estimate)))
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
