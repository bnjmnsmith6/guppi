"""The B-F2-5 eligibility gate: does a kernel projection remain eligible once the applicable assessments are considered?

``decide(projection, evidence, assessments, plan)`` is pure: a function of its arguments only.  ``gate`` and ``gate_all``
gather those arguments read-only from the kernel at one knowledge horizon (``project``, ``explain`` and ``last_seq``, through
``guppi.expectations``) and evaluate the plan's expectations themselves.  Nothing here writes, and the kernel never imports
this package.

Rules (docs/experiments/02-eligibility-gate.md):

G-1 Monotonic.  ``eligible`` implies the kernel's ``actionable``: an answer the kernel does not authorise is denied
    (``kernel_not_actionable``), whatever any assessment says.  The decision type refuses to exist otherwise.
G-2 Corroboration-blind.  Nothing here reads ``corroborates``, a Standing, an independence claim, or an assessment's
    uncertainty codes, and assessments are referred to by an allow-list that leaves those out.  A CONSISTENT outcome lifts
    nothing; it only counts as the coverage a plan requires.  So corroboration can never remove a denial.
Basis.  The answer rests on the projection's supporting observations.  Each is read with its stored kernel codes and its
    ledger-anchored identity (``observation_key``).
Marks (rule 9).  A supporting observation whose stored codes still carry ``meaning_uncorroborated`` (its mapping requires
    corroboration) or ``value_not_validated`` denies, whether or not the kernel's rule 9 lifted the mark for the answer because
    another agreeing source carries neither.  Owner decision 10: rule-9 lifts are denied unconditionally.
Currency.  An assessment bears on the answer if it is about the projection's resource and reads its property.  Each one that
    bears is accepted only if it is of a plan entry for its resource (same expectation id, version and digest, and, when
    evaluable, the entry's context), made at the projection's knowledge horizon (``upto_seq``), and internally valid (its
    numbers follow from its inputs and the declaration; it was not evaluated before its evidence arrived; it describes each
    supporting observation as the evidence does).  Otherwise it is rejected with a typed finding, which denies: evidence from
    different states of knowledge is never combined.  Evaluation time is recorded, not compared: at a fixed horizon an
    assessment's content does not depend on it.  Two different accepted assessments of one entry for one subject: ambiguous.
Relevance (contradictions).  An accepted CONTRADICTED assessment denies an answer when it implicates an observation of the same
    resource and property, from the same source under the same mapping, that is not established to be later than the
    supporting observation.  A contradiction implicates every input and every assumption, including the mapping's meaning,
    which every later observation under that mapping shares; so a newer sample never resolves it.  It stops counting only when,
    at the horizon, the implicated interpretation is no longer admissible (a recorded reinterpretation or a revocation).
Requirements.  For a supporting observation of property p, the plan entries on its resource that list p in ``required_for``
    must cover it: at least one accepted assessment of one of them implicates it (else ``required_assessment_missing``), and no
    accepted one that does is UNEVALUABLE (else ``required_assessment_unevaluable``).  A missing, stale, invalid, ambiguous or
    UNEVALUABLE assessment is never a pass.
Isolation.  Assessments about other resources, or that do not read the property, never bear on the answer.
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from fractions import Fraction
from typing import Iterable, Mapping

from guppi.expectations import Assessment, ContextValue, Expectation, InputRef, Outcome, Sidedness, evaluate, observation_key
from guppi.expectations.evidence import observations
from guppi.kernel import EvidenceKernel, Reason, StateProjection
from guppi.kernel.contract import canon_json

from .contract import AssessmentPlan, Denial, Eligibility, Finding, PlanEntry

MARKS = (Reason.MEANING_UNCORROBORATED, Reason.VALUE_NOT_VALIDATED)


# --------------------------------------------------------------------------- references

def _key(ref: InputRef) -> tuple:
    return tuple(observation_key(ref))


def _sortable(key: tuple) -> tuple:
    return tuple(-1 if x is None else x for x in key)


def evidence_record(ref: InputRef) -> dict:
    """An observation's provenance as the decision records it: ledger-anchored, without session handles or role names."""
    out = ref.record(session=False)
    out.pop("name")
    return out


def assessment_ref(a: Assessment) -> dict:
    """The corroboration-blind reference to an assessment: what it is of, what it found, and over which observations.

    It leaves out ``corroborates`` and ``uncertainties`` (where independence would be expressed), and the evaluation time
    (which does not change an assessment's content at a fixed horizon).  So does its id, unlike ``Assessment.assessment_id``."""
    n = lambda x: None if x is None else str(x)                                   # noqa: E731
    ref = {
        "expectation_id": a.expectation_id, "expectation_version": a.expectation_version, "expectation_digest": a.expectation_digest,
        "resource_id": a.resource_id, "outcome": a.outcome.value if isinstance(a.outcome, Outcome) else repr(a.outcome),
        "subject": list(_key(a.subject)), "inputs": [[i.name, *_key(i)] for i in a.inputs],
        "lhs": n(a.lhs), "rhs": n(a.rhs), "margin": n(a.margin), "tolerance": n(a.tolerance), "unit": a.unit,
        "unevaluable": [[name, getattr(why, "value", repr(why))] for name, why, _ in a.unevaluable],
        "context": [[name, str(c.value), c.unit, c.provenance] for name, c in a.context], "upto_seq": a.upto_seq,
    }
    return {"id": hashlib.sha256(canon_json(ref)).hexdigest(), **ref}


# --------------------------------------------------------------------------- validation of one assessment

def _value(terms, values: Mapping[str, Fraction]) -> Fraction:
    total = Fraction(0)
    for term in terms:
        product = term.coefficient
        for factor in term.factors:
            product *= values[factor]
        total += product
    return total


def _margin(x: Expectation, lhs: Fraction, rhs: Fraction) -> Fraction:
    if x.sidedness is Sidedness.UPPER_BOUND:
        return rhs + x.tolerance - lhs
    if x.sidedness is Sidedness.LOWER_BOUND:
        return lhs - (rhs - x.tolerance)
    return x.tolerance - abs(lhs - rhs)


def _defect(a: Assessment, x: Expectation) -> str | None:
    """Why this assessment's record cannot be a correct evaluation of ``x`` (None if it can).  An independent re-derivation of
    the relation from the recorded inputs and context; it cannot prove the inputs themselves were read from the ledger."""
    declared = {i.name: i for i in x.inputs}
    if not isinstance(a.outcome, Outcome):
        return "the outcome is not a declared Outcome"
    if not a.inputs or a.inputs[0] != a.subject or a.subject.name != x.subject:
        return "the subject is not the declared subject, first among the inputs"
    names = [i.name for i in a.inputs]
    if len(set(names)) != len(names) or any(n not in declared or a.inputs[k].property != declared[n].property for k, n in enumerate(names)):
        return "the inputs are not the declared inputs"
    if any(i.resource_id != a.resource_id for i in a.inputs):
        return "an input is about another resource"
    if any(i.interpretation_seq > a.upto_seq for i in a.inputs):
        return "an input was interpreted after the assessment's knowledge horizon"
    if any(i.received_at > a.evaluated_at for i in a.inputs):
        return "evaluated before its evidence was received"
    if (a.tolerance, a.unit) != (x.tolerance, x.unit):
        return "the tolerance or unit is not the declaration's"
    if a.outcome is Outcome.UNEVALUABLE:
        if not a.unevaluable or (a.lhs, a.rhs, a.margin) != (None, None, None):
            return "UNEVALUABLE without a reason, or with numbers"
        return None
    if a.unevaluable or set(names) != set(declared) or any(i.quality != "valid" for i in a.inputs):
        return "an evaluable outcome needs every declared input, valid, and no unevaluable reason"
    try:
        values = {**{i.name: i.value for i in a.inputs}, **{name: c.value for name, c in a.context}}
        lhs, rhs = _value(x.lhs, values), _value(x.rhs, values)
    except (KeyError, TypeError):
        return "the relation cannot be computed from the recorded inputs and context"
    margin = _margin(x, lhs, rhs)
    if (lhs, rhs, margin) != (a.lhs, a.rhs, a.margin):
        return "the recorded numbers do not follow from the inputs and the declaration"
    if a.outcome is not (Outcome.CONTRADICTED if margin < 0 else Outcome.CONSISTENT):
        return "the outcome does not follow from the margin"
    return None


def _exact(value: object) -> object:
    """A context value as the engine records it when it uses it: an exact Fraction; anything else stays as it is."""
    return Fraction(value) if isinstance(value, (int, Fraction)) and not isinstance(value, bool) else value


def _context(pairs: Iterable[tuple[str, ContextValue]]) -> list:
    return [[name, _exact(c.value), c.unit, c.provenance] for name, c in sorted(pairs, key=lambda kv: kv[0])]


# --------------------------------------------------------------------------- the decision

def decide(projection: StateProjection, evidence: Mapping[int, InputRef], assessments: Iterable[Assessment],
           plan: AssessmentPlan) -> Eligibility:
    """Pure.  ``evidence`` maps obs_id to the ``InputRef`` of each of the projection's observations, as read by
    ``guppi.expectations.evidence.observations`` at the projection's horizon (it supplies the identities, with their
    ordinals, that assessments use).  A missing or foreign ref is a caller error (ValueError), never a permission."""
    r, p = projection.resource_id, projection.property
    basis: list[InputRef] = []
    for obs_id in projection.supporting:
        ref = evidence.get(obs_id)
        if ref is None or ref.obs_id != obs_id or (ref.resource_id, ref.property) != (r, p) or ref.interpretation_seq > projection.upto_seq:
            raise ValueError(f"no evidence for supporting observation {obs_id} of ({r}, {p}) at upto_seq {projection.upto_seq}")
        basis.append(ref)
    basis.sort(key=lambda b: _sortable(_key(b)))
    basis_keys = {_key(b): b for b in basis}
    findings: list[Finding] = []
    used: dict[str, dict] = {}                                           # assessment refs the decision rests on or rejects

    if not projection.actionable:                                        # G-1
        findings.append(Finding(Denial.KERNEL_NOT_ACTIONABLE, detail=f"{projection.status.value}; uncertainties: "
                                + (", ".join(u.value for u in projection.uncertainties) or "none")))

    clean = sorted({b.source_id for b in basis if not {m.value for m in MARKS} & set(b.uncertainties)})
    for b in basis:                                                      # marks, and rule-9 lifts (decision 10)
        for mark in MARKS:
            if mark.value in b.uncertainties:
                lifted = mark not in projection.uncertainties
                how = (f"lifted for the answer by rule 9 (agreeing source(s) without either mark: {', '.join(clean)})" if lifted
                       else "the kernel still applies it")
                findings.append(Finding(Denial(mark.value), basis=_key(b), detail=f"source {b.source_id}, mapping {b.mapping_id} "
                                        f"revision {b.mapping_revision}: {how}"))

    entries = [e for e in plan.entries if e.resource_id == r and p in e.reads]
    accepted: list[tuple[dict, Assessment]] = []
    for a in assessments:                                                # currency
        entry = plan.entry(a.expectation_id, a.resource_id)
        reads = entry.reads if entry is not None else {i.property for i in a.inputs}
        if a.resource_id != r or p not in reads:
            continue                                                     # isolation: it does not bear on this answer
        ref = assessment_ref(a)
        rejection = None
        if entry is None or (entry.expectation.version, entry.expectation.digest) != (a.expectation_version, a.expectation_digest):
            rejection = Finding(Denial.PLAN_MISMATCH, assessment=ref["id"], detail=f"{a.expectation_id} v{a.expectation_version} "
                                f"({a.expectation_digest[:12]}) is not what plan {plan.plan_id} v{plan.version} applies to {r}")
        elif a.upto_seq != projection.upto_seq:
            rejection = Finding(Denial.KNOWLEDGE_MISMATCH, assessment=ref["id"],
                                detail=f"made at upto_seq {a.upto_seq}; the projection is at upto_seq {projection.upto_seq}")
        elif a.outcome is not Outcome.UNEVALUABLE and _context(a.context) != _context(entry.context.items()):
            rejection = Finding(Denial.PLAN_MISMATCH, assessment=ref["id"], detail=f"evaluated in another context than plan "
                                f"{plan.plan_id} v{plan.version} declares for {r}")
        else:
            defect = _defect(a, entry.expectation)
            if defect is None:
                for i in a.inputs:
                    b = basis_keys.get(_key(i))
                    if b is None:
                        if any(i.obs_id == x.obs_id for x in basis):
                            raise ValueError(f"observation {i.obs_id} has another identity in the evidence than in an assessment "
                                             "(read the evidence with guppi.expectations.evidence.observations)")
                    elif evidence_record(i) != evidence_record(b):
                        defect = f"it describes supporting observation {b.obs_id} differently than the evidence at the horizon"
            if defect is not None:
                rejection = Finding(Denial.ASSESSMENT_INVALID, assessment=ref["id"], detail=defect)
        if rejection is not None:
            findings.append(rejection)
            used[ref["id"]] = ref
        else:
            accepted.append((ref, a))

    by_subject: dict[tuple, dict[str, tuple[dict, Assessment]]] = {}
    for ref, a in accepted:                                              # ambiguity: one entry, one subject, one content
        by_subject.setdefault((a.expectation_id, _key(a.subject)), {})[ref["id"]] = (ref, a)
    current: list[tuple[dict, Assessment]] = []
    for (expectation_id, subject), group in sorted(by_subject.items(), key=lambda kv: (kv[0][0], _sortable(kv[0][1]))):
        if len(group) > 1:
            for ref, _ in group.values():
                used[ref["id"]] = ref
                findings.append(Finding(Denial.ASSESSMENT_AMBIGUOUS, assessment=ref["id"], implicated=subject,
                                        detail=f"{len(group)} different assessments of {expectation_id} for one subject observation"))
        else:
            current.extend(group.values())

    for b in basis:                                                      # relevance: contradictions of the same lineage
        for ref, a in current:
            if a.outcome is not Outcome.CONTRADICTED:
                continue
            for o in a.inputs:
                if (o.resource_id, o.property, o.source_id, o.mapping_id) != (b.resource_id, b.property, b.source_id, b.mapping_id):
                    continue
                if o.observed_earliest is not None and b.observed_latest is not None and o.observed_earliest > b.observed_latest:
                    continue                                             # established later than the supporting observation
                used[ref["id"]] = ref
                findings.append(Finding(Denial.CONTRADICTED, basis=_key(b), assessment=ref["id"], implicated=_key(o),
                                        detail=f"{a.expectation_id} v{a.expectation_version}, margin {a.margin} {a.unit}, under "
                                        f"mapping {o.mapping_id} revision {o.mapping_revision} of source {o.source_id}"))

    for b in basis:                                                      # requirements
        required = [e for e in entries if b.property in e.required_for]
        if not required:
            continue
        ids = {e.expectation.expectation_id for e in required}
        covering = [(ref, a) for ref, a in current if a.expectation_id in ids and any(_key(i) == _key(b) for i in a.inputs)]
        for ref, _ in covering:
            used[ref["id"]] = ref
        if not covering:
            findings.append(Finding(Denial.REQUIRED_ASSESSMENT_MISSING, basis=_key(b),
                                    detail=f"plan {plan.plan_id} v{plan.version} requires one of: {', '.join(sorted(ids))}"))
        for ref, a in covering:
            if a.outcome is Outcome.UNEVALUABLE:
                findings.append(Finding(Denial.REQUIRED_ASSESSMENT_UNEVALUABLE, basis=_key(b), assessment=ref["id"],
                                        detail=", ".join(sorted({why.value for _, why, _ in a.unevaluable}))))

    findings = sorted(set(findings), key=Finding.sort_key)
    return Eligibility(
        resource_id=r, property=p, now=projection.now, upto_seq=projection.upto_seq, plan=(plan.plan_id, plan.version, plan.digest),
        kernel_status=projection.status, kernel_actionable=projection.actionable, kernel_uncertainties=projection.uncertainties,
        basis=tuple(evidence_record(b) for b in basis), entries=tuple(sorted((e.record() for e in entries), key=lambda e: e["expectation_id"])),
        assessments=tuple(used[k] for k in sorted(used)), findings=tuple(findings), eligible=not findings,
    )


# --------------------------------------------------------------------------- read-only gathering at one horizon

class _Reader:
    """The evidence of one horizon, read once per target.  At a fixed ``upto_seq`` the admissible observations of a target do not
    depend on the instant asked about, so ``now`` only labels the read."""

    def __init__(self, kernel: EvidenceKernel, *, now: datetime, upto: int) -> None:
        self.kernel, self.now, self.upto, self.cache = kernel, now, upto, {}

    def refs(self, resource_id: str, prop: str) -> list[InputRef]:
        if (resource_id, prop) not in self.cache:
            self.cache[(resource_id, prop)] = observations(self.kernel, resource_id, prop, now=self.now, upto_seq=self.upto)
        return self.cache[(resource_id, prop)]

    def assess(self, entry: PlanEntry) -> tuple[Assessment, ...]:
        """Evaluate one plan entry at the horizon.  An assessment's content does not depend on its evaluation time at a fixed
        horizon, so it is evaluated no earlier than the receipt of every input it could read (the engine refuses earlier ones)."""
        at = max([self.now, *(ref.received_at for prop in sorted(entry.reads) for ref in self.refs(entry.resource_id, prop))])
        return evaluate(self.kernel, entry.expectation, resource_id=entry.resource_id, now=at, context=dict(entry.context),
                        upto_seq=self.upto)


def gate(kernel: EvidenceKernel, resource_id: str, prop: str, *, now: datetime, plan: AssessmentPlan,
         upto_seq: int | None = None) -> Eligibility:
    """Read-only.  Project, read the evidence and evaluate the plan at one knowledge horizon, then ``decide``."""
    upto = kernel.last_seq if upto_seq is None else min(upto_seq, kernel.last_seq)
    reader = _Reader(kernel, now=now, upto=upto)
    projection = kernel.project(resource_id, prop, now=now, upto_seq=upto)
    evidence = {ref.obs_id: ref for ref in reader.refs(resource_id, prop)}
    assessments = [a for e in plan.entries if e.resource_id == resource_id and prop in e.reads for a in reader.assess(e)]
    return decide(projection, evidence, assessments, plan)


def gate_all(kernel: EvidenceKernel, *, now: datetime, plan: AssessmentPlan, upto_seq: int | None = None) -> tuple[Eligibility, ...]:
    """``gate`` for every declared target, reading each target's evidence and evaluating each plan entry once."""
    upto = kernel.last_seq if upto_seq is None else min(upto_seq, kernel.last_seq)
    reader = _Reader(kernel, now=now, upto=upto)
    assessed = {(e.expectation.expectation_id, e.resource_id): reader.assess(e) for e in plan.entries}
    out = []
    for projection in kernel.project_all(now=now, upto_seq=upto):
        r, p = projection.resource_id, projection.property
        evidence = {ref.obs_id: ref for ref in reader.refs(r, p)}
        assessments = [a for e in plan.entries if e.resource_id == r and p in e.reads for a in assessed[(e.expectation.expectation_id, r)]]
        out.append(decide(projection, evidence, assessments, plan))
    return tuple(out)
