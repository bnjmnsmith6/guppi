"""The B-F2-5 eligibility gate: does a kernel projection remain eligible once the applicable assessments are considered?

``decide(projection, evidence, assessments, plan)`` is pure: a function of its arguments only.  ``gate`` and ``gate_all``
gather those arguments read-only from the kernel at one knowledge horizon and evaluate the plan's expectations themselves; they
read the kernel only through ``project``, ``project_all``, ``explain`` and ``last_seq`` (``explain`` through
``guppi.expectations``).  Nothing here writes, and the kernel never imports this package.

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
    bears is accepted only if it is of a plan entry for its resource (same expectation id, version and digest), evaluated in
    exactly the context that entry declares (the context it used, and the context problems it reports, are re-derived from the
    entry), made at the projection's knowledge horizon (``upto_seq``), and internally valid (well formed; its inputs one
    co-sampled set in the declared units; its numbers follow from its inputs and the declaration; it was not evaluated before
    its evidence arrived; it describes each supporting observation as the evidence does).  Otherwise it is rejected with a
    typed finding, which denies: evidence from different states of knowledge is never combined.  The evaluation time is only
    checked against the receipt of the assessment's inputs (internal validity); it is not compared with the projection's
    instant and is not part of the reference, since at a fixed horizon it does not change an assessment's content.  Two different accepted assessments of one entry for one subject: ambiguous (and still a contradiction if one is).
Relevance (contradictions).  An accepted CONTRADICTED assessment denies an answer when it implicates an observation of the same
    resource and property, from the same source, that is not established to be later than the supporting observation.  A
    contradiction implicates every input and every assumption, and cannot tell a changed meaning from a faulty sensor; so
    neither a newer sample nor a report under another of the source's mappings resolves it.  It stops counting only when, at the
    horizon, the implicated interpretation is no longer admissible: a recorded reinterpretation or a revocation.
Requirements.  For each of the plan's requirements on the answer's (resource, property), every supporting observation must be
    covered by an accepted assessment of one of its ``any_of`` expectations (else ``required_assessment_missing``), and no
    accepted assessment of them that covers it may be UNEVALUABLE (else ``required_assessment_unevaluable``).  A missing, stale,
    invalid, ambiguous or UNEVALUABLE assessment is never a pass.
Isolation.  Assessments about other resources, or that do not read the property, never bear on the answer.  A malformed record
    about the resource is set aside only when both its observation references and the plan entry it names show that it does
    not read the property; otherwise it is ``assessment_invalid``.
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from fractions import Fraction
from typing import Iterable, Mapping

from guppi.expectations import (
    UNEVALUABLE_REASONS, Assessment, ContextValue, Expectation, InputRef, Outcome, Sidedness, Why, evaluate, observation_key,
)
from guppi.expectations.evidence import observations
from guppi.kernel import EvidenceKernel, Reason, StateProjection
from guppi.kernel.contract import canon_json

from .contract import AssessmentPlan, Denial, Eligibility, Finding, PlanEntry

MARKS = (Reason.MEANING_UNCORROBORATED, Reason.VALUE_NOT_VALIDATED)
_CONTEXT_PROBLEMS = frozenset({Why.CONTEXT_MISSING, Why.CONTEXT_INVALID, Why.UNIT_MISMATCH})


# --------------------------------------------------------------------------- references

def _key(ref: InputRef) -> tuple:
    return tuple(observation_key(ref))


def _sortable(key: tuple) -> tuple:
    return tuple(-1 if x is None else x for x in key)


def _without_ordinal(key: tuple) -> tuple:
    return key[:4] + key[5:]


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
        "resource_id": a.resource_id, "outcome": a.outcome.value,
        "subject": list(_key(a.subject)), "inputs": [[i.name, *_key(i)] for i in a.inputs],
        "lhs": n(a.lhs), "rhs": n(a.rhs), "margin": n(a.margin), "tolerance": n(a.tolerance), "unit": a.unit,
        "unevaluable": [[name, why.value] for name, why, _ in a.unevaluable],
        "context": [[name, str(c.value), c.unit, c.provenance] for name, c in a.context], "upto_seq": a.upto_seq,
    }
    return {"id": hashlib.sha256(canon_json(ref)).hexdigest(), **ref}


def _int(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _instant(x: object) -> bool:
    return isinstance(x, datetime) and x.utcoffset() is not None


def _ref_malformed(obs: object) -> bool:
    """Whether an observation reference is not well formed (wrong types, or a time with no defined instant).  Its stored
    kernel codes (``reasons``, ``uncertainties``) are only type-checked here."""
    return not (isinstance(obs, InputRef)
                and all(_int(x) for x in (obs.obs_id, obs.ordinal, obs.raw_seq, obs.interpretation_seq, obs.mapping_id))
                and (obs.mapping_revision is None or _int(obs.mapping_revision)) and isinstance(obs.interpretation_verified, bool)
                and all(isinstance(x, str) for x in (obs.name, obs.payload_sha256, obs.source_id, obs.resource_id, obs.property,
                                                     obs.time_basis, obs.quality))
                and all(x is None or isinstance(x, str) for x in (obs.adapter_sha256, obs.unit, obs.reported_unit, obs.observed_at_raw))
                and _instant(obs.received_at) and all(x is None or _instant(x) for x in (obs.observed_at, obs.observed_earliest, obs.observed_latest))
                and all(isinstance(t, tuple) and all(isinstance(c, str) for c in t) for t in (obs.reasons, obs.uncertainties)))


def _malformed(a: object) -> str | None:
    """Why this is not even a well-formed assessment record (None if it is).  Every field the gate reads is type-checked, so a
    malformed record is a typed finding, never an exception."""
    if not isinstance(a, Assessment) or not isinstance(a.outcome, Outcome) or not _int(a.expectation_version) or not all(
            isinstance(x, str) for x in (a.expectation_id, a.expectation_digest, a.resource_id, a.unit)):
        return "not a well-formed assessment"
    if _ref_malformed(a.subject) or not isinstance(a.inputs, tuple) or any(_ref_malformed(i) for i in a.inputs):
        return "its subject and inputs are not well-formed observation references"
    if not isinstance(a.context, tuple) or not all(isinstance(c, tuple) and len(c) == 2 and isinstance(c[0], str) and isinstance(c[1], ContextValue)
                                                   and isinstance(c[1].unit, str) and isinstance(c[1].provenance, str) for c in a.context):
        return "its context is not (name, ContextValue) pairs"
    if not isinstance(a.unevaluable, tuple) or not all(isinstance(u, tuple) and len(u) == 3 and isinstance(u[0], str) and isinstance(u[1], Why) and u[1] in UNEVALUABLE_REASONS
                                                       and isinstance(u[2], str) for u in a.unevaluable):
        return "its unevaluable reasons are not (name, declared reason, detail) triples"
    if not _int(a.upto_seq) or not _instant(a.evaluated_at):
        return "its horizon or evaluation time is not well formed"
    try:
        assessment_ref(a)
    except (TypeError, ValueError, ArithmeticError) as exc:
        return f"its record cannot be read ({type(exc).__name__})"
    return None


def _may_read(a: object, p: str, plan: AssessmentPlan) -> bool:
    """Whether a malformed record about the answer's resource might read property ``p``: it is set aside only when its own
    observation references and the plan entry it names both say that it does not."""
    try:
        props = {i.property for i in (a.subject, *a.inputs)}
        entry = plan.entry(a.expectation_id, a.resource_id)
    except (TypeError, AttributeError):
        return True
    return p in props or (entry is not None and p in entry.reads)


# --------------------------------------------------------------------------- what the plan's context implies

def _exact(value: object) -> object:
    """A context value as the engine records it when it uses it: an exact Fraction; anything else stays as it is."""
    return Fraction(value) if isinstance(value, (int, Fraction)) and not isinstance(value, bool) else value


def _context_pairs(pairs: Iterable[tuple[str, ContextValue]]) -> list:
    return [[name, _exact(c.value), c.unit, c.provenance] for name, c in sorted(pairs, key=lambda kv: kv[0])]


def _expected_context(entry: PlanEntry) -> tuple[list, set[tuple[str, Why]]]:
    """What evaluating ``entry`` must record about its context: the parameters it uses, and the problems it must report
    (the expectation contract's rules, applied to the context the plan declares)."""
    used, problems = [], set()
    for c in entry.expectation.context:
        supplied = entry.context.get(c.name)
        if supplied is None:
            problems.add((c.name, Why.CONTEXT_MISSING))
        elif isinstance(supplied.value, bool) or not isinstance(supplied.value, (int, Fraction)) or \
                not isinstance(supplied.provenance, str) or not supplied.provenance:
            problems.add((c.name, Why.CONTEXT_INVALID))
        elif supplied.unit != c.unit:
            problems.add((c.name, Why.UNIT_MISMATCH))
        elif (c.minimum is not None and supplied.value < c.minimum) or (c.maximum is not None and supplied.value > c.maximum):
            problems.add((c.name, Why.CONTEXT_INVALID))
        else:
            used.append((c.name, supplied))
    return _context_pairs(used), problems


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


def _sample(ref: InputRef) -> tuple:
    """The declared alignment (CO_SAMPLED): one source, resource, payload and interpretation, one event-time statement."""
    return (ref.source_id, ref.resource_id, ref.raw_seq, ref.interpretation_seq, ref.observed_at, ref.observed_earliest, ref.observed_latest)


def _defect(a: Assessment, x: Expectation) -> str | None:
    """Why this assessment's record cannot be a correct evaluation of ``x`` (None if it can).  An independent re-derivation of
    the relation from the recorded inputs and context; it cannot prove that inputs which are not supporting observations were
    read from the ledger, nor that no assessment was left out."""
    declared = {i.name: i for i in x.inputs}
    if not a.inputs or a.inputs[0] != a.subject or a.subject.name != x.subject:
        return "the subject is not the declared subject, first among the inputs"
    names = [i.name for i in a.inputs]
    if len(set(names)) != len(names) or any(n not in declared or a.inputs[k].property != declared[n].property for k, n in enumerate(names)):
        return "the inputs are not the declared inputs"
    if any(i.resource_id != a.resource_id for i in a.inputs):
        return "an input is about another resource"
    if any(_sample(i) != _sample(a.subject) for i in a.inputs):
        return "the inputs are not one co-sampled set (the declared alignment)"
    if any(i.interpretation_seq > a.upto_seq for i in a.inputs):
        return "an input was interpreted after the assessment's knowledge horizon"
    if any(i.received_at > a.evaluated_at for i in a.inputs):
        return "evaluated before its evidence was received"
    if (a.tolerance, a.unit) != (x.tolerance, x.unit):
        return "the tolerance or unit is not the declaration's"
    if any(name not in declared and name not in {c.name for c in x.context} for name, _, _ in a.unevaluable):
        return "an unevaluable reason names neither a declared input nor a declared parameter"
    if a.outcome is Outcome.UNEVALUABLE:
        if not a.unevaluable or (a.lhs, a.rhs, a.margin) != (None, None, None):
            return "UNEVALUABLE without a reason, or with numbers"
        return None
    if a.unevaluable or set(names) != set(declared) or any(i.quality != "valid" for i in a.inputs):
        return "an evaluable outcome needs every declared input, valid, and no unevaluable reason"
    if any(i.unit != declared[i.name].unit or not isinstance(i.value, Fraction) for i in a.inputs):
        return "an evaluable outcome needs every input as an exact number in its declared unit"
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


# --------------------------------------------------------------------------- the decision

def decide(projection: StateProjection, evidence: Mapping[int, InputRef], assessments: Iterable[Assessment],
           plan: AssessmentPlan) -> Eligibility:
    """Pure.  ``evidence`` maps obs_id to the ``InputRef`` of each of the projection's observations, as read by
    ``guppi.expectations.evidence.observations`` at the projection's horizon (it supplies the identities, with their
    ordinals, that assessments use).  A supporting observation with no ref, or a ref for another observation handle, another
    target or a later horizon, is a caller error (ValueError).

    It checks every assessment it is handed (see "Currency").  It takes as given what it cannot check: that ``projection`` and
    ``evidence`` are the kernel's reads at that horizon (a doctored projection or evidence ref is not detected), that no
    assessment was left out (omitting a CONTRADICTED one removes its denial), and the values of inputs that are not supporting
    observations.  ``gate`` and ``gate_all`` read and evaluate everything themselves and need no such trust."""
    if isinstance(assessments, (str, bytes, bytearray, memoryview, Mapping)):
        raise ValueError("assessments must be an iterable of assessments, not a bare string, bytes-like object or mapping")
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

    accepted: list[tuple[dict, Assessment]] = []
    for a in assessments:                                                # currency
        malformed = _malformed(a)
        if malformed is not None:
            if getattr(a, "resource_id", None) == r and _may_read(a, p, plan):    # it might bear on this answer: never ignore it
                rid = hashlib.sha256(repr(a).encode()).hexdigest()
                findings.append(Finding(Denial.ASSESSMENT_INVALID, assessment=rid, detail=malformed))
                used[rid] = {"id": rid, "malformed": malformed}
            continue
        entry = plan.entry(a.expectation_id, a.resource_id)
        if a.resource_id != r or p not in ({i.property for i in a.inputs} | (entry.reads if entry is not None else set())):
            continue                                                     # isolation: it does not bear on this answer
        ref = assessment_ref(a)
        rejection = None
        if entry is None or (entry.expectation.version, entry.expectation.digest) != (a.expectation_version, a.expectation_digest):
            rejection = Finding(Denial.PLAN_MISMATCH, assessment=ref["id"], detail=f"{a.expectation_id} v{a.expectation_version} "
                                f"({a.expectation_digest[:12]}) is not what plan {plan.plan_id} v{plan.version} applies to {r}")
        elif a.upto_seq != projection.upto_seq:
            rejection = Finding(Denial.KNOWLEDGE_MISMATCH, assessment=ref["id"],
                                detail=f"made at upto_seq {a.upto_seq}; the projection is at upto_seq {projection.upto_seq}")
        else:
            context, problems = _expected_context(entry)
            reported = {(name, why) for name, why, _ in a.unevaluable if name in {c.name for c in entry.expectation.context}}
            if _context_pairs(a.context) != context or reported != problems:
                rejection = Finding(Denial.PLAN_MISMATCH, assessment=ref["id"], detail=f"evaluated in another context than plan "
                                    f"{plan.plan_id} v{plan.version} declares for {r}")
            else:
                defect = _defect(a, entry.expectation)
                if defect is None:
                    for i in a.inputs:
                        b = basis_keys.get(_key(i))
                        if b is None:
                            if any(i.obs_id == x.obs_id and _without_ordinal(_key(i)) == _without_ordinal(_key(x)) for x in basis):
                                defect = ("it gives a supporting observation another ordinal than the evidence (the evidence must be "
                                          "read with guppi.expectations.evidence.observations at the projection's horizon)")
                        elif evidence_record(i) != evidence_record(b):
                            defect = "it describes a supporting observation differently than the evidence at the horizon"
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
    ambiguous: list[tuple[dict, Assessment]] = []
    for (expectation_id, subject), group in sorted(by_subject.items(), key=lambda kv: (kv[0][0], _sortable(kv[0][1]))):
        if len(group) > 1:
            for ref, a in group.values():
                used[ref["id"]] = ref
                ambiguous.append((ref, a))
                findings.append(Finding(Denial.ASSESSMENT_AMBIGUOUS, assessment=ref["id"], implicated=subject,
                                        detail=f"{len(group)} different assessments of {expectation_id} for one subject observation"))
        else:
            current.extend(group.values())

    for b in basis:                                                      # relevance: contradictions of the same lineage
        for ref, a in current + ambiguous:
            if a.outcome is not Outcome.CONTRADICTED:
                continue
            for o in a.inputs:
                if (o.resource_id, o.property, o.source_id) != (b.resource_id, b.property, b.source_id):
                    continue
                if o.observed_earliest is not None and b.observed_latest is not None and o.observed_earliest > b.observed_latest:
                    continue                                             # established later than the supporting observation
                used[ref["id"]] = ref
                findings.append(Finding(Denial.CONTRADICTED, basis=_key(b), assessment=ref["id"], implicated=_key(o),
                                        detail=f"{a.expectation_id} v{a.expectation_version}, margin {a.margin} {a.unit}, under "
                                        f"mapping {o.mapping_id} revision {o.mapping_revision} of source {o.source_id}"))

    requirements = [q for q in plan.requirements if (q.resource_id, q.property) == (r, p)]
    for b in basis:                                                      # requirements
        for q in requirements:
            covers = lambda pairs: [(ref, a) for ref, a in pairs if a.expectation_id in q.any_of and _key(b) in {_key(i) for i in a.inputs}]  # noqa: E731
            covering = covers(current)
            for ref, _ in covering:
                used[ref["id"]] = ref
            if not covering and not covers(ambiguous):                   # an ambiguous cover is already denied as ambiguous
                findings.append(Finding(Denial.REQUIRED_ASSESSMENT_MISSING, basis=_key(b),
                                        detail=f"plan {plan.plan_id} v{plan.version} requires one of: {', '.join(sorted(q.any_of))}"))
            for ref, a in covering:
                if a.outcome is Outcome.UNEVALUABLE:
                    findings.append(Finding(Denial.REQUIRED_ASSESSMENT_UNEVALUABLE, basis=_key(b), assessment=ref["id"],
                                            detail=", ".join(sorted({why.value for _, why, _ in a.unevaluable}))))

    entries = [e for e in plan.entries if e.resource_id == r and p in e.reads]
    findings = sorted(set(findings), key=Finding.sort_key)
    return Eligibility(
        resource_id=r, property=p, now=projection.now, upto_seq=projection.upto_seq, plan=(plan.plan_id, plan.version, plan.digest),
        kernel_status=projection.status, kernel_actionable=projection.actionable, kernel_uncertainties=projection.uncertainties,
        basis=tuple(evidence_record(b) for b in basis), entries=tuple(sorted((e.record() for e in entries), key=lambda e: e["expectation_id"])),
        requirements=tuple(q.record() for q in sorted(requirements, key=lambda q: sorted(q.any_of))),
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
