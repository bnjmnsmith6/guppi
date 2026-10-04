"""B-F2-3's vocabulary: the subject a question is about, the evaluation context outside the ledger, and the cross-source
assessment (docs/experiments/02-b-f2-3-specification.md, sections 7 and 11).

A ``CrossAssessment`` is deliberately not an ``guppi.expectations.Assessment``: it neither subclasses nor imitates one, so
nothing that accepts expectation assessments (B-F2-5 above all) can take one by mistake (C-5).  Pure data; no I/O.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from fractions import Fraction
from typing import Any, Mapping

from guppi.expectations import InputRef, Outcome, Standing
from guppi.kernel.contract import canon_json, to_us

from . import parameters as P


@dataclass(frozen=True)
class SubjectRef:
    """The subject sample, as a question names it: a source's observation of a property at a device-clock instant (E-3)."""
    source_id: str
    property: str
    observed_at: datetime


@dataclass
class EvaluationContext:
    """What B-F2-3 reads besides the ledger: registered plans and declarations (each with the ledger position it was
    registered at), case files by sha256, and the adapters that can decode case payloads (checked against the ledger's
    pinned fingerprints before use)."""
    plans: Mapping[str, tuple[dict, int]] = field(default_factory=dict)          # digest -> (plan, registered_at_seq)
    declarations: Mapping[str, tuple[dict, int]] = field(default_factory=dict)   # digest -> (declaration, registered_at_seq)
    cases: Mapping[str, dict] = field(default_factory=dict)                      # sha256 -> case file
    adapters: Mapping[str, Any] = field(default_factory=dict)                    # adapter_ref -> adapter


def _f(x: Fraction | None) -> str | None:
    return None if x is None else str(x)


@dataclass(frozen=True)
class CrossAssessment:
    """One evaluation of a declared relation between a subject sample and one reference source (section 11).

    ``outcome`` is CONSISTENT, CONTRADICTED or UNEVALUABLE.  ``codes`` are the section 11 codes (accepted common modes are
    listed separately, on a corroborating assessment only).  ``level`` is the independence level, or None when evaluation
    stopped before admissibility (step 1)."""
    relation_id: str
    relation_digest: str
    plan_digest: str
    parameters_digest: str
    resource_id: str
    reference_source: str
    subject: InputRef | None
    reference: InputRef | None
    outcome: Outcome
    codes: tuple[str, ...]
    level: str | None
    corroborates: bool
    lhs: Fraction | None = None
    rhs: Fraction | None = None
    tolerance: Fraction | None = None
    margin: Fraction | None = None
    discrimination: tuple[tuple[str, str], ...] = ()                     # (hypothesis, verdict), in a fixed order
    independence: tuple[tuple[str, str], ...] = ()                       # (check, code) for each failing check
    cases: tuple[tuple[str, str], ...] = ()                              # (case sha256, verdict)
    accepted_common_modes: tuple[str, ...] = ()
    not_distinguished: tuple[str, ...] = ()
    evaluated_at: datetime | None = None
    upto_seq: int = 0
    kind: str = "cross_source"

    def record(self, *, session: bool = True) -> dict:
        ref = lambda r: None if r is None else r.record(session=session)       # noqa: E731
        return {
            "kind": self.kind, "relation_id": self.relation_id, "relation_digest": self.relation_digest,
            "plan_digest": self.plan_digest, "parameters_digest": self.parameters_digest, "resource_id": self.resource_id,
            "reference_source": self.reference_source, "subject": ref(self.subject), "reference": ref(self.reference),
            "outcome": self.outcome.value, "codes": sorted(self.codes), "level": self.level, "corroborates": self.corroborates,
            "lhs": _f(self.lhs), "rhs": _f(self.rhs), "tolerance": _f(self.tolerance), "margin": _f(self.margin),
            "discrimination": [list(x) for x in self.discrimination], "independence": [list(x) for x in self.independence],
            "cases": [list(x) for x in self.cases], "accepted_common_modes": list(self.accepted_common_modes),
            "not_distinguished": list(self.not_distinguished),
            "evaluated_at_us": None if self.evaluated_at is None else to_us(self.evaluated_at), "upto_seq": self.upto_seq,
        }

    @property
    def assessment_id(self) -> str:
        """sha256 of the canonical record without session-local handles: equal for an equal ledger prefix, context and
        evaluation time."""
        return hashlib.sha256(canon_json(self.record(session=False))).hexdigest()

    @property
    def admissible(self) -> bool:
        return self.level == P.REQUIRED_INDEPENDENCE

    def implicates(self) -> tuple[InputRef, ...]:
        return tuple(r for r in (self.subject, self.reference) if r is not None)


@dataclass(frozen=True)
class StandingResult:
    """What ``standing_at`` found: the subject's Standing, every assessment it rests on, or the refusal (C-4)."""
    standing: Standing | None
    refused: str | None
    cross_assessments: tuple[CrossAssessment, ...] = ()
    b_f2_1_assessments: tuple[Any, ...] = ()
    subject: InputRef | None = None
