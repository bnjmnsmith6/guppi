"""The eligibility gate's vocabulary: an explicit, versioned assessment plan, and a typed decision with its provenance.

Pure data, like the evidence and expectation contracts it builds on.  No I/O, and no knowledge of any source, domain or
property name: a plan names properties and resources as data, and this module never does.

The gate (``guppi.eligibility.core``) decides whether a kernel projection *remains* eligible once the applicable expectation
assessments are considered.  It can only take eligibility away: ``eligible`` implies the kernel's ``actionable``, and the
decision refuses to exist otherwise (G-1).  It is a research signal with no consumer.  See
docs/experiments/02-eligibility-gate.md.
"""
from __future__ import annotations

import enum
import hashlib
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any, Mapping

from guppi.expectations import ContextValue, Expectation
from guppi.kernel import Reason, Status
from guppi.kernel.contract import canon_json, to_us


class Denial(str, enum.Enum):
    """Why an answer is not eligible.  Every code only removes eligibility; none can grant it."""
    KERNEL_NOT_ACTIONABLE = "kernel_not_actionable"            # the projection is not actionable: nothing can make it eligible (G-1)
    CONTRADICTED = "contradicted"                              # a relevant, unresolved contradiction (see ``gate``, "Relevance")
    REQUIRED_ASSESSMENT_MISSING = "required_assessment_missing"  # the plan requires an assessment of this observation; there is none
    REQUIRED_ASSESSMENT_UNEVALUABLE = "required_assessment_unevaluable"  # ... and it could not be evaluated (never a pass)
    MEANING_UNCORROBORATED = "meaning_uncorroborated"          # a supporting observation's meaning still requires corroboration,
    VALUE_NOT_VALIDATED = "value_not_validated"                # ... or its value was never validated, even if rule 9 lifted the mark
    KNOWLEDGE_MISMATCH = "knowledge_mismatch"                  # an assessment from another knowledge horizon (stale): rejected
    PLAN_MISMATCH = "plan_mismatch"                            # an assessment of an expectation, version or context the plan does not apply
    ASSESSMENT_INVALID = "assessment_invalid"                  # an assessment whose record does not follow from its inputs and declaration
    ASSESSMENT_AMBIGUOUS = "assessment_ambiguous"              # two different assessments of one plan entry for one subject observation


def _typed(value: object) -> list:
    """A context value as recorded: its type is part of what was declared (2500 and "2500" are different declarations)."""
    return [type(value).__name__, str(value)]


@dataclass(frozen=True)
class PlanEntry:
    """One declared expectation applied to one resource, with the context it is evaluated in.  The context is copied into a
    read-only mapping, so a validated plan cannot change afterwards."""
    expectation: Expectation
    resource_id: str
    context: Mapping[str, ContextValue]

    def __post_init__(self) -> None:
        if not isinstance(self.expectation, Expectation) or not isinstance(self.resource_id, str) or not self.resource_id:
            raise ValueError("a plan entry names one declared expectation and one resource")
        declared = {c.name for c in self.expectation.context}
        if not isinstance(self.context, Mapping) or not set(self.context) <= declared \
                or not all(isinstance(v, ContextValue) for v in self.context.values()):
            raise ValueError(f"context must give ContextValues for declared parameters only: {sorted(declared)}")
        object.__setattr__(self, "context", MappingProxyType(dict(self.context)))

    @property
    def reads(self) -> frozenset[str]:
        return frozenset(i.property for i in self.expectation.inputs)

    def record(self) -> dict:
        return {"expectation_id": self.expectation.expectation_id, "expectation_version": self.expectation.version,
                "expectation_digest": self.expectation.digest, "resource_id": self.resource_id,
                "context": [[name, *_typed(c.value), c.unit, c.provenance] for name, c in sorted(self.context.items())]}


@dataclass(frozen=True)
class Requirement:
    """Every supporting observation of ``property`` on ``resource_id`` must be covered by an accepted assessment of one of the
    expectations in ``any_of`` (alternatives: each applies to some samples, e.g. a % or a W reading of power), and every such
    assessment that covers it must be evaluable.  A plan that requires two checks lists two requirements.  Declared policy,
    supplied by whoever states the plan; the gate never invents one."""
    resource_id: str
    property: str
    any_of: frozenset[str]

    def __post_init__(self) -> None:
        if not isinstance(self.resource_id, str) or not self.resource_id or not isinstance(self.property, str) or not self.property \
                or not isinstance(self.any_of, frozenset) or not self.any_of or not all(isinstance(x, str) for x in self.any_of):
            raise ValueError("a requirement names a resource, a property, and a non-empty frozenset of expectation ids")

    def record(self) -> dict:
        return {"resource_id": self.resource_id, "property": self.property, "any_of": sorted(self.any_of)}


@dataclass(frozen=True)
class AssessmentPlan:
    """Which expectations apply to which resources, in which context (``entries``), and which assessments are required
    (``requirements``).  Versioned: a decision names the plan (id, version, digest) it was made under, so a changed plan is a
    different, visible input."""
    plan_id: str
    version: int
    entries: tuple[PlanEntry, ...]
    requirements: tuple[Requirement, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.plan_id, str) or not self.plan_id or isinstance(self.version, bool) or not isinstance(self.version, int) \
                or self.version < 1:
            raise ValueError("a plan has an id and a version >= 1")
        if not isinstance(self.entries, tuple) or not all(isinstance(e, PlanEntry) for e in self.entries) \
                or not isinstance(self.requirements, tuple) or not all(isinstance(r, Requirement) for r in self.requirements):
            raise ValueError("entries and requirements are tuples of PlanEntry and Requirement")
        keys = [(e.expectation.expectation_id, e.resource_id) for e in self.entries]
        if len(set(keys)) != len(keys):
            raise ValueError("one entry per (expectation, resource)")
        digests: dict[tuple[str, int], str] = {}
        for e in self.entries:
            x = e.expectation
            if digests.setdefault((x.expectation_id, x.version), x.digest) != x.digest:
                raise ValueError(f"two different declarations claim {x.expectation_id} version {x.version}")
        for r in self.requirements:
            readers = {e.expectation.expectation_id for e in self.entries if e.resource_id == r.resource_id and r.property in e.reads}
            if not r.any_of <= readers:
                raise ValueError(f"requirement on ({r.resource_id}, {r.property}) names expectations the plan does not apply there "
                                 f"to that property: {sorted(r.any_of - readers)}")

    def record(self) -> dict:
        return {"plan_id": self.plan_id, "version": self.version,
                "entries": sorted((e.record() for e in self.entries), key=lambda r: (r["resource_id"], r["expectation_id"])),
                "requirements": sorted((r.record() for r in self.requirements), key=lambda r: (r["resource_id"], r["property"], r["any_of"]))}

    @property
    def digest(self) -> str:
        return hashlib.sha256(canon_json(self.record())).hexdigest()

    def entry(self, expectation_id: str, resource_id: str) -> PlanEntry | None:
        return next((e for e in self.entries if (e.expectation.expectation_id, e.resource_id) == (expectation_id, resource_id)), None)


@dataclass(frozen=True)
class Finding:
    """One reason an answer is not eligible, with what it rests on.

    ``basis`` is the ledger-anchored key (``guppi.expectations.observation_key``) of the supporting observation it concerns
    (None when it concerns the whole answer); ``assessment`` the gate's corroboration-blind reference id of the assessment it
    rests on; ``implicated`` the key of the observation that assessment implicates (for a contradiction, possibly an earlier
    sample of the same lineage).
    """
    code: Denial
    basis: tuple | None = None
    assessment: str | None = None
    implicated: tuple | None = None
    detail: str = ""

    def record(self) -> dict:
        return {"code": self.code.value, "basis": None if self.basis is None else list(self.basis), "assessment": self.assessment,
                "implicated": None if self.implicated is None else list(self.implicated), "detail": self.detail}

    def sort_key(self) -> tuple:
        k = lambda t: () if t is None else tuple(-1 if x is None else x for x in t)     # noqa: E731
        return self.code.value, k(self.basis), self.assessment or "", k(self.implicated), self.detail


@dataclass(frozen=True)
class Eligibility:
    """The gate's decision about one projection: whether it remains eligible, every reason it does not, and its provenance.

    * the question: ``resource_id``, ``property``, the instant asked about (``now``) and the knowledge horizon (``upto_seq``);
    * the plan it was decided under: ``plan`` = (id, version, digest), and the plan entries and requirements that bear on
      this answer;
    * the kernel's answer: status, ``actionable`` and uncertainties, unchanged;
    * ``basis``: the supporting observations, each with its full ledger-anchored provenance (raw payload, interpretation,
      mapping revision, adapter, source, values, times, stored uncertainties);
    * ``assessments``: the corroboration-blind references (with ids) of every assessment the decision used or rejected;
    * ``findings``: every reason, sorted.  ``eligible`` is True exactly when there are none.
    """
    resource_id: str
    property: str
    now: datetime
    upto_seq: int
    plan: tuple[str, int, str]
    kernel_status: Status
    kernel_actionable: bool
    kernel_uncertainties: tuple[Reason, ...]
    basis: tuple[dict, ...]
    entries: tuple[dict, ...]
    requirements: tuple[dict, ...]
    assessments: tuple[dict, ...]
    findings: tuple[Finding, ...]
    eligible: bool

    def __post_init__(self) -> None:
        if self.eligible and not self.kernel_actionable:                  # G-1, as an invariant of the type itself
            raise RuntimeError("an answer the kernel does not authorise can never be eligible")
        if self.eligible != (not self.findings):
            raise RuntimeError("eligible exactly when nothing denies it")

    @property
    def codes(self) -> frozenset[Denial]:
        return frozenset(f.code for f in self.findings)

    def record(self) -> dict:
        return {
            "resource_id": self.resource_id, "property": self.property, "now_us": to_us(self.now), "upto_seq": self.upto_seq,
            "plan": list(self.plan), "kernel": {"status": self.kernel_status.value, "actionable": self.kernel_actionable,
                                                "uncertainties": [u.value for u in self.kernel_uncertainties]},
            "basis": list(self.basis), "entries": list(self.entries), "requirements": list(self.requirements),
            "assessments": list(self.assessments),
            "findings": [f.record() for f in self.findings], "eligible": self.eligible,
        }

    @property
    def decision_id(self) -> str:
        """sha256 of the canonical record: equal for an equal question, horizon, plan, evidence and assessments."""
        return hashlib.sha256(canon_json(_plain(self.record()))).hexdigest()


def _plain(value: Any) -> Any:
    """Tuples to lists, recursively, so the canonical encoding does not depend on how a key was built."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value
