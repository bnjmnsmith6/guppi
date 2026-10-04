"""The deterministic relation engine: evaluate one declared expectation over the evidence of one resource.

One assessment per observation of the subject property (valid or not) that is admissible at ``upto_seq``.  Inputs are paired
only under the declared alignment (``co_sampled``); anything that cannot be paired, or is invalid, ambiguous or in the wrong
unit, makes the assessment UNEVALUABLE with a reason.  It is never a pass.

Read-only: the engine uses ``project``, ``explain`` and ``last_seq`` and nothing else, so evaluation can change no evidence.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from fractions import Fraction
from typing import Mapping

from guppi.kernel import EvidenceKernel, Reason
from guppi.kernel.contract import to_us

from .contract import (
    Assessment, ContextValue, Expectation, Independence, InputRef, Outcome, Sidedness, Term, Why, observation_key,
)
from .evidence import observations


def evaluate(kernel: EvidenceKernel, expectation: Expectation, *, resource_id: str, now: datetime,
             context: Mapping[str, ContextValue] | None = None, upto_seq: int | None = None) -> tuple[Assessment, ...]:
    """Assess every subject observation of ``resource_id`` known at ``upto_seq`` (default: everything), at evaluation time ``now``."""
    upto = kernel.last_seq if upto_seq is None else min(upto_seq, kernel.last_seq)
    known = {i.name: observations(kernel, resource_id, i.property, now=now, upto_seq=upto) for i in expectation.inputs}
    late = [r for refs in known.values() for r in refs if r.received_at > now]
    if late:
        raise ValueError(f"evaluation time {now} precedes the receipt of evidence it would assess ({late[0].received_at})")
    subjects = known[expectation.subject]
    ordered = sorted(subjects, key=lambda r: tuple(-1 if x is None else x for x in observation_key(r)))
    return tuple(_assess(expectation, resource_id, s, known, dict(context or {}), now, upto) for s in ordered)


def co_sampled(a: InputRef, b: InputRef) -> bool:
    """The same sample: same source, resource, raw payload and interpretation, and an identical event-time statement."""
    return (a.source_id, a.resource_id, a.raw_seq, a.interpretation_seq, a.observed_at, a.observed_earliest, a.observed_latest) == \
           (b.source_id, b.resource_id, b.raw_seq, b.interpretation_seq, b.observed_at, b.observed_earliest, b.observed_latest)


def overlaps(a: InputRef, b: InputRef) -> bool:
    """Whether two observations' admissible event-time intervals intersect.  An unbounded earliest end extends forever; an
    observation with no admissible bounds at all (time basis ``none``) has no usable event time, so it overlaps nothing."""
    if a.observed_latest is None or b.observed_latest is None:
        return False
    lo = lambda r: None if r.observed_earliest is None else to_us(r.observed_earliest)     # noqa: E731
    return (lo(a) is None or lo(a) <= to_us(b.observed_latest)) and (lo(b) is None or lo(b) <= to_us(a.observed_latest))


def _value(terms: tuple[Term, ...], values: Mapping[str, Fraction]) -> Fraction:
    total = Fraction(0)
    for term in terms:
        product = term.coefficient
        for factor in term.factors:
            product *= values[factor]
        total += product
    return total


def _judge(sidedness: Sidedness, lhs: Fraction, rhs: Fraction, tolerance: Fraction) -> tuple[Outcome, Fraction]:
    """(outcome, margin): margin >= 0 is how far inside the bound, < 0 how far outside."""
    if sidedness is Sidedness.UPPER_BOUND:
        margin = rhs + tolerance - lhs
    elif sidedness is Sidedness.LOWER_BOUND:
        margin = lhs - (rhs - tolerance)
    else:
        margin = tolerance - abs(lhs - rhs)
    return (Outcome.CONTRADICTED if margin < 0 else Outcome.CONSISTENT), margin


def _assess(x: Expectation, resource_id: str, subject: InputRef, known: Mapping[str, list[InputRef]],
            context: Mapping[str, ContextValue], now: datetime, upto: int) -> Assessment:
    declared = {i.name: i for i in x.inputs}
    subject = _named(subject, x.subject)
    gathered: dict[str, InputRef] = {x.subject: subject}
    problems: list[tuple[str, Why, str]] = []

    for inp in x.inputs:
        candidates = [r for r in known[inp.name] if co_sampled(r, subject)]
        if inp.name == x.subject:                     # another reading of the subject for the same sample: which one is it?
            if len(candidates) > 1:
                problems.append((inp.name, Why.INPUT_AMBIGUOUS, f"{len(candidates)} co-sampled observations of {inp.property}"))
            continue
        if len(candidates) > 1:
            problems.append((inp.name, Why.INPUT_AMBIGUOUS, f"{len(candidates)} co-sampled observations of {inp.property}"))
        elif candidates:
            gathered[inp.name] = _named(candidates[0], inp.name)
        elif any(r.raw_seq == subject.raw_seq or overlaps(r, subject) for r in known[inp.name]):
            problems.append((inp.name, Why.INPUT_NOT_CO_SAMPLED, f"{inp.property} is reported, but not for this sample"))
        else:
            problems.append((inp.name, Why.INPUT_MISSING, f"no observation of {inp.property} overlaps this sample's event time"))

    for name in (x.subject, *(i.name for i in x.inputs if i.name != x.subject)):          # subject first, then declaration order
        ref = gathered.get(name)
        if ref is None:
            continue
        if ref.quality != "valid":
            problems.append((name, Why.INPUT_INVALID, f"{ref.property} is stored invalid: {', '.join(ref.reasons) or 'no reason'}"))
        elif ref.unit != declared[name].unit or not isinstance(ref.value, Fraction):
            problems.append((name, Why.UNIT_MISMATCH, f"{ref.property} is in {ref.unit!r}, the declaration requires {declared[name].unit!r}"))

    used_context: list[tuple[str, ContextValue]] = []
    for c in x.context:
        supplied = context.get(c.name)
        if supplied is None:
            problems.append((c.name, Why.CONTEXT_MISSING, f"no {c.name} declared for {resource_id}"))
        elif not isinstance(supplied, ContextValue) or isinstance(supplied.value, bool) or \
                not isinstance(supplied.value, (int, Fraction)) or not isinstance(supplied.provenance, str) or not supplied.provenance:
            problems.append((c.name, Why.CONTEXT_INVALID, f"context {c.name} is not an exact number with a stated provenance: {supplied!r}"))
        elif supplied.unit != c.unit:
            problems.append((c.name, Why.UNIT_MISMATCH, f"context {c.name} is in {supplied.unit!r}, the declaration requires {c.unit!r}"))
        elif (c.minimum is not None and supplied.value < c.minimum) or (c.maximum is not None and supplied.value > c.maximum):
            problems.append((c.name, Why.CONTEXT_INVALID,
                             f"context {c.name} = {supplied.value} {c.unit} is outside the declared range [{c.minimum}, {c.maximum}]"))
        else:
            used_context.append((c.name, ContextValue(Fraction(supplied.value), supplied.unit, supplied.provenance)))

    inputs = tuple(gathered[n] for n in (x.subject, *(i.name for i in x.inputs if i.name != x.subject)) if n in gathered)
    kernel_uncertainties = {u for r in inputs for u in r.uncertainties}
    if any(not r.interpretation_verified for r in inputs):
        kernel_uncertainties.add(Reason.DERIVATION_UNVERIFIED.value)

    lhs = rhs = margin = None
    if problems:
        outcome, layer = Outcome.UNEVALUABLE, set()
    else:
        values = {**{n: r.value for n, r in gathered.items()}, **{n: c.value for n, c in used_context}}
        lhs, rhs = _value(x.lhs, values), _value(x.rhs, values)
        outcome, margin = _judge(x.sidedness, lhs, rhs, x.tolerance)
        layer = {Why.INTERNAL_CONSISTENCY_ONLY.value} if x.independence is Independence.SAME_PAYLOAD else set()
        if x.sidedness is not Sidedness.TWO_SIDED:
            layer.add(Why.ONE_SIDED.value)
        if used_context:
            layer.add(Why.CONTEXT_ASSUMED.value)

    return Assessment(
        expectation_id=x.expectation_id, expectation_version=x.version, expectation_digest=x.digest, resource_id=resource_id,
        subject=subject, outcome=outcome, inputs=inputs, context=tuple(sorted(used_context, key=lambda item: item[0])), lhs=lhs, rhs=rhs,
        tolerance=x.tolerance, margin=margin, unit=x.unit, unevaluable=tuple(problems),
        uncertainties=tuple(sorted(kernel_uncertainties | layer)), assumptions=tuple(a.code for a in x.assumptions),
        not_distinguished=x.not_distinguished if outcome is Outcome.CONTRADICTED else (),
        corroborates=outcome is Outcome.CONSISTENT and x.can_corroborate, evaluated_at=now, upto_seq=upto,
    )


def _named(ref: InputRef, name: str) -> InputRef:
    return replace(ref, name=name)
